from typing import Protocol


class DeleteConversationPort(Protocol):
    async def handle(self, conversation_id: str, owner: str) -> None: ...
