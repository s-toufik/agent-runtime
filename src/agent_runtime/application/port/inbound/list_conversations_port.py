from typing import Protocol

from agent_runtime.domain.conversation.transcript import Transcript


class ListConversationsPort(Protocol):
    async def handle(self, owner: str) -> list[Transcript]: ...
