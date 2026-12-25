from dataclasses import dataclass

from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.thinking import Thinking
from agent_runtime.domain.turn.turn_settings import TurnSettings


@dataclass(frozen=True, slots=True)
class TurnDefaults:
    model: ModelChoice
    settings: TurnSettings

    def choice(self, model: str, thinking: Thinking | None) -> ModelChoice:
        return ModelChoice(
            model.strip() or self.model.name,
            self.model.thinking if thinking is None else thinking,
        )
