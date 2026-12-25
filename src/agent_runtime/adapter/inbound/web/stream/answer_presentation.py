from agent_runtime.domain.event.turn_event import TurnEvent
from agent_runtime.domain.turn.answer import Answer
from agent_runtime.domain.turn.outcome import Outcome
from agent_runtime.domain.turn.token_usage import TokenUsage

APPROVAL_PROMPT: str = (
    "Reply **yes** to approve the plan, **Drop plan** to cancel, or specify any required changes."
)


def answer_content(event: TurnEvent) -> str:
    answer: Answer | None = event.answer
    if answer is None:
        return ""
    if answer.outcome is Outcome.AWAITING_APPROVAL:
        return f"{answer.text}\n\n---\n{APPROVAL_PROMPT}"
    return answer.text


def answer_metadata(event: TurnEvent) -> dict[str, str]:
    answer: Answer | None = event.answer
    usage: TokenUsage | None = event.usage
    fields: dict[str, str] = {}
    if event.duration_ms > 0:
        fields["elapsed_time"] = _format_duration(event.duration_ms)
    if usage is not None and usage.input_tokens > 0:
        fields["input_tokens"] = str(usage.input_tokens)
    if usage is not None and usage.output_tokens > 0:
        fields["output_tokens"] = str(usage.output_tokens)
    if event.model:
        fields["model"] = event.model
    if not event.answered_by.is_empty:
        fields["answered_by"] = ", ".join(event.answered_by.models)
    if answer is not None:
        fields["outcome"] = str(answer.outcome)
    if answer is not None and answer.resumable:
        fields["resumable"] = "true"
    if event.tools:
        fields["tools"] = ", ".join(event.tools)

    fields["iteration"] = str(event.steps_taken)
    fields["max_iteration"] = str(event.max_steps)
    return fields


def _format_duration(duration_ms: int) -> str:
    seconds = max(0, duration_ms) // 1000
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"
