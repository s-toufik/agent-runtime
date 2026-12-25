from dataclasses import dataclass
from typing import Any

from a2a.types.a2a_pb2 import AgentExtension

from agent_runtime.domain.a2a.turn_options import (
    AUTO_APPROVE_KEY,
    MODEL_KEY,
    THINKING_KEY,
    TURN_OPTIONS_URI,
)
from agent_runtime.domain.turn.thinking import Thinking

__all__ = [
    "AUTO_APPROVE_KEY",
    "MODEL_KEY",
    "THINKING_KEY",
    "TURN_OPTIONS_URI",
    "requested_options",
    "turn_options_extension",
]

LEVELS: str = ", ".join(level.value for level in Thinking)

DESCRIPTION: str = (
    f"Message metadata the agent reads. '{MODEL_KEY}': the model of the turn, one the LLM "
    f"gateway serves (default: the agent's default). '{THINKING_KEY}': how hard the model "
    f"thinks, one of {LEVELS} (default: the agent's default). '{AUTO_APPROVE_KEY}': true runs "
    "a plan without waiting for a 'yes' in the same task."
)


@dataclass(frozen=True, slots=True)
class RequestedOptions:
    model: str = ""
    auto_approve: bool = False
    thinking: Thinking | None = None


def turn_options_extension() -> AgentExtension:
    return AgentExtension(uri=TURN_OPTIONS_URI, description=DESCRIPTION, required=False)


def requested_options(metadata: dict[str, Any]) -> RequestedOptions:
    model: Any = metadata.get(MODEL_KEY)
    auto_approve: Any = metadata.get(AUTO_APPROVE_KEY)
    return RequestedOptions(
        model=model.strip() if isinstance(model, str) else "",
        auto_approve=auto_approve is True,
        thinking=_thinking(metadata.get(THINKING_KEY)),
    )


def _thinking(value: Any) -> Thinking | None:
    levels = {level.value: level for level in Thinking}
    return levels.get(value.strip().lower()) if isinstance(value, str) else None
