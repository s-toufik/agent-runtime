from agent_runtime.application.port.outbound.conversation_memory import ConversationMemory
from agent_runtime.application.port.outbound.transcript_repository import TranscriptRepository
from agent_runtime.domain.exception.conversation_not_found_exception import (
    ConversationNotFoundException,
)


class DeleteConversation:
    def __init__(self, transcripts: TranscriptRepository, memory: ConversationMemory) -> None:
        self._transcripts = transcripts
        self._memory = memory

    async def handle(self, conversation_id: str, owner: str) -> None:
        transcript = await self._transcripts.get(conversation_id)
        if transcript is None:
            raise ConversationNotFoundException(conversation_id)
        transcript.ensure_owned_by(owner)
        await self._memory.forget(conversation_id)
        await self._transcripts.delete(conversation_id)
