from agent_runtime.application.port.outbound.transcript_repository import TranscriptRepository
from agent_runtime.domain.conversation.transcript import Transcript


class ListConversations:
    def __init__(self, transcripts: TranscriptRepository) -> None:
        self._transcripts = transcripts

    async def handle(self, owner: str) -> list[Transcript]:
        return await self._transcripts.owned_by(owner)
