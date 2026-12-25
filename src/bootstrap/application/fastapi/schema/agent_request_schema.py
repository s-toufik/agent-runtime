from pydantic import BaseModel, Field

from agent_runtime.domain.request.agent_request import AgentRequest
from agent_runtime.domain.turn.thinking import Thinking


class AgentRequestSchema(BaseModel):
    message: str = Field(min_length=1)
    model_name: str = ""
    request_id: str
    auto_approve: bool = False
    thinking: Thinking | None = None

    def to_domain(self, owner: str) -> AgentRequest:
        return AgentRequest(
            message=self.message,
            model_name=self.model_name,
            request_id=self.request_id,
            auto_approve=self.auto_approve,
            owner=owner,
            thinking=self.thinking,
        )
