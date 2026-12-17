from typing import Protocol


class OpenConversationPort(Protocol):
    async def handle(self, conversation_id: str, owner: str) -> None: ...
