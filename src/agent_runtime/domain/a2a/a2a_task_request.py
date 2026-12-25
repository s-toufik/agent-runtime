from dataclasses import dataclass

from agent_runtime.domain.turn.thinking import Thinking


@dataclass(frozen=True, slots=True)
class A2aTaskRequest:
    text: str
    context_id: str
    model_name: str = ""
    auto_approve: bool = False
    thinking: Thinking | None = None
