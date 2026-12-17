from typing import Protocol


class PurgeConversationsPort(Protocol):
    async def handle(self) -> int: ...
