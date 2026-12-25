from dataclasses import dataclass

from agent_runtime.domain.turn.thinking import Thinking


@dataclass(frozen=True, slots=True)
class ModelChoice:
    name: str
    thinking: Thinking = Thinking.NONE

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("a model choice needs a model name")
