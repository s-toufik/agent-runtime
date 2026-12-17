from typing import Protocol

from agent_runtime.domain.conversation.transcript import Transcript


class GetConversationPort(Protocol):
    async def handle(self, conversation_id: str, owner: str) -> Transcript: ...
