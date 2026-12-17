from pydantic import BaseModel, Field

from agent_runtime.adapter.inbound.web.stream.schema.message_stream_type import MessageStreamType


class ReplayedEventSchema(BaseModel):
    type: MessageStreamType
    content: str
    metadata: dict[str, str] = Field(default_factory=dict)
