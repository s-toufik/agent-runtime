from agent_runtime.application.port.outbound.transcript_repository import TranscriptRepository


class OpenConversation:
    def __init__(self, transcripts: TranscriptRepository) -> None:
        self._transcripts = transcripts

    async def handle(self, conversation_id: str, owner: str) -> None:
        saved = await self._transcripts.get(conversation_id)
        if saved is not None:
            saved.ensure_owned_by(owner)
