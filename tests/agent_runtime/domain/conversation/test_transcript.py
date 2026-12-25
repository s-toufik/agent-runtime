from datetime import UTC, datetime, timedelta

import pytest

from agent_runtime.domain.conversation.transcript import UNTITLED, Exchange, Transcript
from agent_runtime.domain.event.progress import Progress, ProgressKind
from agent_runtime.domain.event.turn_event import TurnEvent
from agent_runtime.domain.exception.conversation_not_found_exception import (
    ConversationNotFoundException,
)
from agent_runtime.domain.turn.answer import Answer
from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.outcome import Outcome
from agent_runtime.domain.turn.turn import Turn
from agent_runtime.domain.workflow.step import Step

AT = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)


def test_a_transcript_is_titled_by_the_first_line_of_its_first_request() -> None:
    transcript = Transcript.started("c1", "a1b2", "  Plan dinner\nfor four people", AT)

    assert (transcript.title, transcript.created_at, transcript.updated_at) == (
        "Plan dinner",
        AT,
        AT,
    )


def test_a_long_first_line_is_cut_and_marked() -> None:
    title = Transcript.started("c1", "a1b2", "word " * 30, AT).title

    assert len(title) <= 61 and title.endswith("…")


def test_a_blank_request_gives_an_untitled_transcript() -> None:
    assert Transcript.started("c1", "a1b2", "   ", AT).title == UNTITLED


def test_continuing_keeps_the_title_and_takes_the_last_change_and_outcome() -> None:
    later = AT + timedelta(minutes=5)
    turn = Turn(request="hello", model=ModelChoice("m"))
    turn.finish(Answer("### Plan", Outcome.AWAITING_APPROVAL))
    exchange = Exchange.asked("hello", AT).after(TurnEvent.finished(turn))

    transcript = Transcript.started("c1", "a1b2", "hello", AT).continued(exchange, later)

    assert (transcript.title, transcript.created_at, transcript.updated_at) == (
        "hello",
        AT,
        later,
    )
    assert transcript.outcome is Outcome.AWAITING_APPROVAL


def test_an_exchange_without_an_answer_has_no_outcome() -> None:
    exchange = Exchange.asked("hello", AT).after(TurnEvent.failed("boom")).interrupted()

    assert exchange.outcome is None


def test_someone_else_s_transcript_is_not_found() -> None:
    transcript = Transcript.started("c1", "a1b2", "hello", AT)

    transcript.ensure_owned_by("a1b2")
    with pytest.raises(ConversationNotFoundException, match="c1"):
        transcript.ensure_owned_by("z9")


def test_an_exchange_keeps_only_the_events_a_replay_needs() -> None:
    turn = Turn(request="hi", model=ModelChoice("m"))
    progress = TurnEvent.progressed(Progress(ProgressKind.AGENT, name="kitchen"))
    kept = [progress, TurnEvent.finished(turn), TurnEvent.failed("boom")]
    skipped = [TurnEvent.entering(Step.PLAN, turn), TurnEvent.answer_delta("Hel")]

    exchange = Exchange.asked("hi", AT)
    for event in [skipped[0], kept[0], skipped[1], kept[1], kept[2]]:
        exchange = exchange.after(event)

    assert exchange.events == tuple(kept)
    assert not exchange.stopped and exchange.interrupted().stopped
