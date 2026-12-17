import asyncio
import traceback
from collections.abc import AsyncGenerator, Callable

from pycraftcore.context.request_id_context import request_id_context
from pycraftcore.logger.port import Logger
from pycraftcore.web.sse import with_heartbeat

from agent_runtime.adapter.inbound.exception.server_at_capacity_exception import (
    ServerAtCapacityException,
)
from agent_runtime.adapter.inbound.web.stream.sse_presenter import SsePresenter
from agent_runtime.application.port.inbound.handle_message_port import HandleMessagePort
from agent_runtime.application.port.inbound.open_conversation_port import OpenConversationPort
from agent_runtime.application.port.outbound.turn_event_stream import TurnEventStream
from agent_runtime.application.turn.running_turn import RunningTurn
from agent_runtime.domain.request.agent_request import AgentRequest


class StreamAgentController:
    def __init__(
        self,
        use_case: HandleMessagePort,
        conversations: OpenConversationPort,
        stream_events: Callable[[], TurnEventStream],
        logger: Logger,
        max_concurrent_streams: int = 200,
        presenter: SsePresenter | None = None,
        heartbeat_seconds: float | None = 15.0,
    ) -> None:
        self._use_case = use_case
        self._conversations = conversations
        self._stream_events = stream_events
        self._logger = logger
        self._admission = asyncio.Semaphore(max_concurrent_streams)
        self._presenter = presenter or SsePresenter()
        self._heartbeat_seconds = heartbeat_seconds

    async def execute(self, request: AgentRequest) -> AsyncGenerator[bytes]:
        if request.request_id:
            request_id_context.set(request.request_id)

        if request.owner is not None:
            await self._conversations.handle(request.request_id, request.owner)

        if self._admission.locked():
            self._logger.warning("rejected: server at capacity")
            raise ServerAtCapacityException("Server is at capacity, please retry.")

        await self._admission.acquire()

        try:
            self._logger.info("stream request accepted")
            events: TurnEventStream = self._stream_events()
            turn = RunningTurn.start(self._use_case, request, events)
        except Exception:
            self._admission.release()
            raise

        turn.when_ended(self._admission.release)
        return with_heartbeat(self._frames(request, events, turn), self._heartbeat_seconds)

    async def _frames(
        self,
        request: AgentRequest,
        events: TurnEventStream,
        turn: RunningTurn,
    ) -> AsyncGenerator[bytes]:
        try:
            async for event in events:
                for chunk in self._presenter.present(event, request.request_id):
                    yield chunk
            yield self._presenter.complete()

        except asyncio.CancelledError, GeneratorExit:
            self._logger.warning("stream cancelled by the client")
            raise
        except Exception as exception:
            trace: str = "".join(traceback.format_exception(exception))
            self._logger.error(f"unhandled streaming error:\n{trace}")
            yield self._presenter.error(trace)
            raise
        finally:
            await turn.stop()
