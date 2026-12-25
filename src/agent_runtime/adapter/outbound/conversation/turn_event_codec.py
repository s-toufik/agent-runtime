from typing import Any

from agent_runtime.domain.event.progress import Progress
from agent_runtime.domain.event.turn_event import TurnEvent, TurnEventKind
from agent_runtime.domain.turn.answer import Answer
from agent_runtime.domain.turn.answered_by import AnsweredBy
from agent_runtime.domain.turn.outcome import Outcome
from agent_runtime.domain.turn.token_usage import TokenUsage


class TurnEventCodec:
    def encode(self, event: TurnEvent) -> dict[str, Any]:
        fields: dict[str, Any] = {"kind": event.kind.value}
        match event.kind:
            case TurnEventKind.PROGRESS:
                fields["progress"] = event.progress.to_dict() if event.progress else None
            case TurnEventKind.FINISHED:
                fields |= {
                    "answer": _answer(event.answer),
                    "steps_taken": event.steps_taken,
                    "max_steps": event.max_steps,
                    "model": event.model,
                    "tools": list(event.tools),
                    "usage": _usage(event.usage),
                    "answered_by": list(event.answered_by.models),
                    "duration_ms": event.duration_ms,
                }
            case TurnEventKind.FAILED:
                fields["error"] = event.error
            case _:
                pass
        return fields

    def decode(self, fields: dict[str, Any]) -> TurnEvent | None:
        match fields.get("kind"):
            case TurnEventKind.PROGRESS:
                progress = Progress.from_dict(fields.get("progress"))
                return TurnEvent.progressed(progress) if progress else None
            case TurnEventKind.FINISHED:
                return TurnEvent(
                    TurnEventKind.FINISHED,
                    answer=_to_answer(fields.get("answer")),
                    steps_taken=int(fields.get("steps_taken", 0)),
                    max_steps=int(fields.get("max_steps", 0)),
                    model=str(fields.get("model", "")),
                    tools=tuple(str(tool) for tool in fields.get("tools", ())),
                    usage=_to_usage(fields.get("usage")),
                    answered_by=AnsweredBy.of(str(m) for m in fields.get("answered_by") or ()),
                    duration_ms=int(fields.get("duration_ms", 0)),
                )
            case TurnEventKind.FAILED:
                return TurnEvent.failed(str(fields.get("error", "")))
            case _:
                return None


def _answer(answer: Answer | None) -> dict[str, Any] | None:
    if answer is None:
        return None
    return {"text": answer.text, "outcome": answer.outcome.value, "resumable": answer.resumable}


def _to_answer(fields: Any) -> Answer | None:
    if not isinstance(fields, dict):
        return None
    return Answer(
        str(fields.get("text", "")),
        Outcome(fields.get("outcome", Outcome.ANSWERED)),
        bool(fields.get("resumable", False)),
    )


def _usage(usage: TokenUsage | None) -> dict[str, int] | None:
    if usage is None:
        return None
    return {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
    }


def _to_usage(fields: Any) -> TokenUsage | None:
    if not isinstance(fields, dict):
        return None
    return TokenUsage(
        int(fields.get("input_tokens", 0)),
        int(fields.get("output_tokens", 0)),
        int(fields.get("total_tokens", 0)),
    )
