from dataclasses import dataclass

from agent_runtime.domain.turn.thinking import Thinking


@dataclass(frozen=True, slots=True)
class AgentRequest:
    message: str
    model_name: str
    request_id: str
    auto_approve: bool = False
    owner: str | None = None
    thinking: Thinking | None = None
