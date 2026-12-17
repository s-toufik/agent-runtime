from datetime import UTC, datetime

from agent_runtime.application.use_case.open_conversation import OpenConversation
from agent_runtime.domain.conversation.transcript import Exchange, Transcript

NOW: datetime = datetime(2026, 12, 17, 9, 30, tzinfo=UTC)


class FixedClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class InMemoryTranscripts:
    def __init__(self, *transcripts: Transcript) -> None:
        self.transcripts: dict[str, Transcript] = {t.id: t for t in transcripts}
        self.recorded: dict[str, list[Exchange]] = {t.id: list(t.exchanges) for t in transcripts}

    async def get(self, conversation_id: str) -> Transcript | None:
        return self.transcripts.get(conversation_id)

    async def exchanges(self, conversation_id: str) -> tuple[Exchange, ...]:
        return tuple(self.recorded.get(conversation_id, []))

    async def owned_by(self, owner: str) -> list[Transcript]:
        owned = [t for t in self.transcripts.values() if t.owner == owner]
        return sorted(owned, key=lambda transcript: transcript.updated_at, reverse=True)

    async def record(self, transcript: Transcript, exchange: Exchange) -> None:
        self.transcripts[transcript.id] = transcript
        self.recorded.setdefault(transcript.id, []).append(exchange)

    async def delete(self, conversation_id: str) -> None:
        self.transcripts.pop(conversation_id, None)
        self.recorded.pop(conversation_id, None)

    async def delete_idle_since(self, cutoff: datetime) -> int:
        idle = [t.id for t in self.transcripts.values() if t.updated_at < cutoff]
        for conversation_id in idle:
            await self.delete(conversation_id)
        return len(idle)


class InMemoryConversationMemory:
    def __init__(self, *idle: str) -> None:
        self.idle = list(idle)
        self.forgotten: list[str] = []
        self.cutoffs: list[datetime] = []

    async def idle_since(self, cutoff: datetime) -> list[str]:
        self.cutoffs.append(cutoff)
        return list(self.idle)

    async def forget(self, conversation_id: str) -> None:
        self.forgotten.append(conversation_id)


def open_conversations(transcripts: InMemoryTranscripts | None = None) -> OpenConversation:
    return OpenConversation(transcripts or InMemoryTranscripts())
