from dataclasses import dataclass

from agent_runtime.domain.turn.model_choice import ModelChoice


@dataclass(frozen=True, slots=True)
class ToolContext:
    conversation: str
    model: ModelChoice
