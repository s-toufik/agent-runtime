from agent_runtime.application.port.outbound.transcript_repository import TranscriptRepository
from agent_runtime.domain.conversation.transcript import Transcript
from agent_runtime.domain.exception.conversation_not_found_exception import (
    ConversationNotFoundException,
)


class GetConversation:
    def __init__(self, transcripts: TranscriptRepository) -> None:
        self._transcripts = transcripts

    async def handle(self, conversation_id: str, owner: str) -> Transcript:
        transcript = await self._transcripts.get(conversation_id)
        if transcript is None:
            raise ConversationNotFoundException(conversation_id)
        transcript.ensure_owned_by(owner)
        return transcript.with_exchanges(await self._transcripts.exchanges(conversation_id))
