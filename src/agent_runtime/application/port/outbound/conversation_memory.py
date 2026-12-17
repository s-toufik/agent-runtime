from datetime import datetime
from typing import Protocol


class ConversationMemory(Protocol):
    async def idle_since(self, cutoff: datetime) -> list[str]: ...

    async def forget(self, conversation_id: str) -> None: ...
