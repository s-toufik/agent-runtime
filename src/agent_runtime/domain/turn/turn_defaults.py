from dataclasses import dataclass

from agent_runtime.domain.turn.turn_settings import TurnSettings


@dataclass(frozen=True, slots=True)
class TurnDefaults:
    model: str
    settings: TurnSettings

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise ValueError("the default model is empty")

    def model_for(self, requested: str) -> str:
        return requested.strip() or self.model
