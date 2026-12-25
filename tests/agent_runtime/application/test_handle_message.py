import asyncio
from collections.abc import AsyncIterator

import pytest

from agent_runtime.application.agent.activity_tracker import ActivityTracker
from agent_runtime.application.port.inbound.handle_message_port import (
    AGENT_UNAVAILABLE_MESSAGE,
    MODEL_REJECTED_MESSAGE,
)
from agent_runtime.domain.conversation.transcript import Transcript
from agent_runtime.domain.event.progress import Progress, ProgressKind
from agent_runtime.domain.event.turn_event import TurnEvent, TurnEventKind
from agent_runtime.domain.exception.agent_unavailable_exception import (
    AgentUnavailableException,
)
from agent_runtime.domain.exception.model_rejected_exception import ModelRejectedException
from agent_runtime.domain.request.agent_request import AgentRequest
from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.thinking import Thinking
from agent_runtime.domain.turn.turn import Turn
from agent_runtime.domain.turn.turn_settings import TurnSettings
from tests.agent_runtime.application.fakes import ListEventStream, turn_defaults
from tests.support.conversations import NOW, InMemoryTranscripts
from tests.support.workflow import handle_message

REQUEST = AgentRequest(message="hello", model_name="m", request_id="c1")


class RecordingRunner:
    def __init__(self, failure: Exception | None = None) -> None:
        self._failure = failure
        self.turns: list[tuple[str, Turn]] = []

    async def run(self, conversation_id: str, turn: Turn) -> AsyncIterator[TurnEvent]:
        self.turns.append((conversation_id, turn))
        if self._failure is not None:
            raise self._failure
        yield TurnEvent.finished(turn)


async def test_the_turn_is_run_on_the_conversation_and_its_events_published(logger) -> None:
    runner, events = RecordingRunner(), ListEventStream()
    settings = TurnSettings(max_steps=3)

    await handle_message(runner, turn_defaults(settings), logger).handle(REQUEST, events)

    conversation_id, turn = runner.turns[0]
    assert conversation_id == "c1"
    assert (turn.request, turn.model, turn.settings) == ("hello", ModelChoice("m"), settings)
    assert [event.kind for event in events.events] == [TurnEventKind.FINISHED]
    assert events.completed


async def test_the_requested_model_is_passed_on_as_it_is(logger) -> None:
    runner = RecordingRunner()
    request = AgentRequest(message="hello", model_name="groq/gpt-oss-120b", request_id="c1")

    await handle_message(runner, turn_defaults(), logger).handle(request, ListEventStream())

    assert runner.turns[0][1].model == ModelChoice("groq/gpt-oss-120b")


async def test_a_turn_without_a_model_runs_on_the_default_one(logger) -> None:
    runner = RecordingRunner()
    request = AgentRequest(message="hello", model_name="", request_id="c1")

    await handle_message(runner, turn_defaults(), logger).handle(request, ListEventStream())

    assert runner.turns[0][1].model == ModelChoice("m")


async def test_the_requested_thinking_is_passed_on(logger) -> None:
    runner = RecordingRunner()
    request = AgentRequest(
        message="hello", model_name="groq/gpt-oss-20b", request_id="c1", thinking=Thinking.HIGH
    )

    await handle_message(runner, turn_defaults(), logger).handle(request, ListEventStream())

    assert runner.turns[0][1].model == ModelChoice("groq/gpt-oss-20b", Thinking.HIGH)


async def test_an_unavailable_agent_reports_a_friendly_error(logger) -> None:
    events = ListEventStream()
    runner = RecordingRunner(AgentUnavailableException("llm down"))

    await handle_message(runner, turn_defaults(), logger).handle(REQUEST, events)

    assert events.events == [TurnEvent.failed(AGENT_UNAVAILABLE_MESSAGE)]
    assert events.completed


async def test_any_other_failure_reports_the_trace(logger) -> None:
    events = ListEventStream()

    await handle_message(RecordingRunner(RuntimeError("boom")), turn_defaults(), logger).handle(
        REQUEST, events
    )

    assert events.events[0].kind is TurnEventKind.FAILED
    assert "boom" in events.events[0].error
    assert logger.messages("error")


async def test_a_rejected_model_request_reports_a_short_error_and_logs_the_trace(logger) -> None:
    events = ListEventStream()
    runner = RecordingRunner(ModelRejectedException("404 page not found"))

    await handle_message(runner, turn_defaults(), logger).handle(REQUEST, events)

    assert events.events == [
        TurnEvent.failed(MODEL_REJECTED_MESSAGE.format(reason="404 page not found"))
    ]
    assert "Traceback" not in events.events[0].error
    assert any("Traceback" in message for message in logger.messages("error"))
    assert events.completed


async def test_the_auto_approve_choice_reaches_the_turn(logger) -> None:
    runner = RecordingRunner()
    request = AgentRequest(message="go", model_name="m", request_id="c1", auto_approve=True)

    await handle_message(runner, turn_defaults(), logger).handle(request, ListEventStream())

    assert runner.turns[0][1].options.auto_approve is True


async def test_a_finished_turn_is_logged_with_its_outcome_and_duration(logger) -> None:
    await handle_message(RecordingRunner(), turn_defaults(), logger).handle(
        REQUEST, ListEventStream()
    )

    [finished] = logger.messages("info")
    assert finished.startswith("turn finished: no answer, 0/")
    assert finished.endswith("s")


class _EndlessRunner:
    async def run(self, conversation_id: str, turn: Turn) -> AsyncIterator[TurnEvent]:
        await asyncio.Event().wait()
        yield TurnEvent.finished(turn)


async def test_a_cancelled_turn_is_logged_and_still_cancelled(logger) -> None:
    events = ListEventStream()
    task = asyncio.create_task(
        handle_message(_EndlessRunner(), turn_defaults(), logger).handle(REQUEST, events)
    )
    await asyncio.sleep(0)

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert logger.messages("warning")[0].startswith("turn cancelled after ")
    assert events.completed


class _ProgressingRunner:
    async def run(self, conversation_id: str, turn: Turn) -> AsyncIterator[TurnEvent]:
        yield TurnEvent.answer_delta("Hel")
        yield TurnEvent.progressed(Progress(ProgressKind.AGENT, name="kitchen", state="working"))
        yield TurnEvent.finished(turn)


OWNED = AgentRequest(message="plan dinner", model_name="m", request_id="c1", owner="a1b2")


async def test_a_person_s_turn_is_kept_in_their_transcript(logger) -> None:
    transcripts = InMemoryTranscripts()

    await handle_message(_ProgressingRunner(), turn_defaults(), logger, transcripts).handle(
        OWNED, ListEventStream()
    )

    transcript = transcripts.transcripts["c1"]
    assert (transcript.owner, transcript.title, transcript.updated_at) == (
        "a1b2",
        "plan dinner",
        NOW,
    )
    [exchange] = transcripts.recorded["c1"]
    assert exchange.request == "plan dinner"
    assert [event.kind for event in exchange.events] == [
        TurnEventKind.PROGRESS,
        TurnEventKind.FINISHED,
    ]
    assert not exchange.stopped


async def test_a_turn_without_an_owner_keeps_no_transcript(logger) -> None:
    transcripts = InMemoryTranscripts()

    await handle_message(RecordingRunner(), turn_defaults(), logger, transcripts).handle(
        REQUEST, ListEventStream()
    )

    assert transcripts.transcripts == {}


async def test_a_cancelled_turn_is_kept_as_stopped(logger) -> None:
    transcripts = InMemoryTranscripts()
    task = asyncio.create_task(
        handle_message(_EndlessRunner(), turn_defaults(), logger, transcripts).handle(
            OWNED, ListEventStream()
        )
    )
    await asyncio.sleep(0)

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    [exchange] = transcripts.recorded["c1"]
    assert exchange.stopped and exchange.events == ()


async def test_a_transcript_that_cannot_be_kept_does_not_fail_the_turn(logger) -> None:
    someone_else = Transcript.started("c1", "z9", "hello", NOW)
    events = ListEventStream()

    await handle_message(
        RecordingRunner(), turn_defaults(), logger, InMemoryTranscripts(someone_else)
    ).handle(OWNED, events)

    assert [event.kind for event in events.events] == [TurnEventKind.FINISHED]
    assert logger.messages("warning")[0].startswith("transcript not kept")
    assert events.completed


async def test_a_running_turn_counts_in_the_activity(logger) -> None:
    activity = ActivityTracker()
    task = asyncio.create_task(
        handle_message(_EndlessRunner(), turn_defaults(), logger, activity=activity).handle(
            REQUEST, ListEventStream()
        )
    )
    await asyncio.sleep(0)

    running = activity.snapshot().turns
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert (running, activity.snapshot().turns) == (1, 0)
