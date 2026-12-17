from collections.abc import Callable
from datetime import datetime, timedelta

from agent_runtime.application.port.outbound.conversation_memory import ConversationMemory
from agent_runtime.application.port.outbound.transcript_repository import TranscriptRepository


class PurgeConversations:
    def __init__(
        self,
        memory: ConversationMemory,
        transcripts: TranscriptRepository,
        ttl: timedelta,
        clock: Callable[[], datetime],
    ) -> None:
        self._memory = memory
        self._transcripts = transcripts
        self._ttl = ttl
        self._clock = clock

    async def handle(self) -> int:
        cutoff = self._clock() - self._ttl
        idle = await self._memory.idle_since(cutoff)
        for conversation_id in idle:
            await self._memory.forget(conversation_id)
        await self._transcripts.delete_idle_since(cutoff)
        return len(idle)
