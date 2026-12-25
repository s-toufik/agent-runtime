import json

import pytest

from agent_runtime.adapter.outbound.conversation.turn_event_codec import TurnEventCodec
from agent_runtime.domain.event.progress import Progress, ProgressKind
from agent_runtime.domain.event.turn_event import TurnEvent, TurnEventKind
from agent_runtime.domain.turn.answer import Answer
from agent_runtime.domain.turn.answered_by import AnsweredBy
from agent_runtime.domain.turn.outcome import Outcome
from agent_runtime.domain.turn.token_usage import TokenUsage

CODEC = TurnEventCodec()

FINISHED = TurnEvent(
    TurnEventKind.FINISHED,
    answer=Answer("### Plan", Outcome.AWAITING_APPROVAL, resumable=True),
    steps_taken=3,
    max_steps=8,
    model="qwen3-8b",
    tools=("search", "delegate_tasks"),
    usage=TokenUsage(120, 40, 160),
    answered_by=AnsweredBy(("groq/gpt-oss-20b", "nvidia/lightning")),
    duration_ms=4200,
)


@pytest.mark.parametrize(
    "event",
    [
        TurnEvent.progressed(Progress(ProgressKind.AGENT, path=("kitchen",), name="chef")),
        FINISHED,
        TurnEvent(TurnEventKind.FINISHED, max_steps=8),
        TurnEvent.failed("boom"),
    ],
)
def test_a_replayed_event_comes_back_as_it_was_kept(event: TurnEvent) -> None:
    stored = json.loads(json.dumps(CODEC.encode(event)))

    assert CODEC.decode(stored) == event


@pytest.mark.parametrize(
    "fields",
    [{}, {"kind": "answer_delta", "text": "Hel"}, {"kind": "progress", "progress": None}],
)
def test_what_cannot_be_replayed_decodes_to_nothing(fields: dict) -> None:
    assert CODEC.decode(fields) is None
