from pydantic import BaseModel, Field, SecretStr

from agent_runtime.adapter.outbound.llm.enum.reasoning_effort import ReasoningEffort


class ModelConnector(BaseModel):
    base_url: str = Field(min_length=1)
    api_key: SecretStr | None
    timeout_seconds: float
    name: str = "llm"


class ModelParameters(BaseModel):
    temperature: float
    max_output_tokens: int
    reasoning_effort: ReasoningEffort | None = None
    stream_usage: bool = True
