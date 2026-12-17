import asyncio
import time
import traceback
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import replace

from pycraftcore.logger.port import Logger

from agent_runtime.application.agent.activity_tracker import ActivityTracker
from agent_runtime.application.conversation.transcript_log import TranscriptLog
from agent_runtime.application.port.inbound.handle_message_port import (
    AGENT_UNAVAILABLE_MESSAGE,
    MODEL_REJECTED_MESSAGE,
    UNKNOWN_MODEL_MESSAGE,
)
from agent_runtime.application.port.outbound.model_registry import ModelRegistry
from agent_runtime.application.port.outbound.turn_event_stream import TurnEventStream
from agent_runtime.application.port.outbound.workflow_runner import WorkflowRunner
from agent_runtime.domain.conversation.transcript import Exchange
from agent_runtime.domain.event.turn_event import TurnEvent, TurnEventKind
from agent_runtime.domain.exception.agent_unavailable_exception import (
    AgentUnavailableException,
)
from agent_runtime.domain.exception.model_rejected_exception import ModelRejectedException
from agent_runtime.domain.exception.unknown_model_exception import UnknownModelException
from agent_runtime.domain.request.agent_request import AgentRequest
from agent_runtime.domain.turn.turn import Turn
from agent_runtime.domain.turn.turn_options import TurnOptions


class HandleMessage:
    def __init__(
        self,
        workflow: WorkflowRunner,
        models: ModelRegistry,
        activity: ActivityTracker,
        transcripts: TranscriptLog,
        logger: Logger,
    ) -> None:
        self._workflow = workflow
        self._models = models
        self._activity = activity
        self._transcripts = transcripts
        self._logger = logger

    async def handle(self, request: AgentRequest, events: TurnEventStream) -> None:
        started: float = time.monotonic()
        exchange = self._transcripts.exchange(request)
        with self._activity.turn():
            try:
                async with aclosing(self._turn_events(request, started)) as turn_events:
                    async for event in turn_events:
                        exchange = exchange.after(event)
                        await events.publish(event)
            except asyncio.CancelledError:
                self._logger.warning(f"turn cancelled after {_elapsed(started)}")
                exchange = exchange.interrupted()
                raise
            finally:
                await self._keep(request, exchange)
                await events.complete()

    async def _turn_events(
        self, request: AgentRequest, started: float
    ) -> AsyncGenerator[TurnEvent]:
        try:
            model: str = self._models.model_for(request.model_name)
            turn = Turn(
                request=request.message,
                model=model,
                settings=self._models.turn_settings(model),
                options=TurnOptions(auto_approve=request.auto_approve),
            )
            async for event in self._workflow.run(request.request_id, turn):
                if event.kind is TurnEventKind.FINISHED:
                    event = self._with_duration(event, started)
                    self._logger.info(
                        f"turn finished: {_outcome(event)}, {_summary(event, started)}"
                    )
                yield event
        except AgentUnavailableException as exception:
            self._logger.warning(f"agent unavailable: {exception}")
            yield TurnEvent.failed(AGENT_UNAVAILABLE_MESSAGE)
        except UnknownModelException as exception:
            self._logger.warning(f"unknown model: {exception}")
            yield TurnEvent.failed(UNKNOWN_MODEL_MESSAGE.format(reason=exception))
        except ModelRejectedException as exception:
            trace: str = "".join(traceback.format_exception(exception))
            self._logger.error(f"model server rejected the request:\n{trace}")
            yield TurnEvent.failed(MODEL_REJECTED_MESSAGE.format(reason=exception))
        except Exception as exception:
            trace: str = "".join(traceback.format_exception(exception))
            self._logger.error(f"unhandled agent error:\n{trace}")
            yield TurnEvent.failed(trace)

    async def _keep(self, request: AgentRequest, exchange: Exchange) -> None:
        try:
            await self._transcripts.keep(request, exchange)
        except Exception as exception:
            self._logger.warning(f"transcript not kept: {exception}")

    def _with_duration(self, event: TurnEvent, started: float) -> TurnEvent:
        try:
            return replace(event, duration_ms=int((time.monotonic() - started) * 1000))
        except Exception as exception:
            self._logger.warning(f"duration stamping failed: {exception}")
            return event


def _outcome(event: TurnEvent) -> str:
    return str(event.answer.outcome) if event.answer else "no answer"


def _summary(event: TurnEvent, started: float) -> str:
    return f"{event.steps_taken}/{event.max_steps} steps in {_elapsed(started)}"


def _elapsed(started: float) -> str:
    return f"{time.monotonic() - started:.1f}s"
