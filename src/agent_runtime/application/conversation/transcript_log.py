from collections.abc import Callable
from datetime import datetime

from agent_runtime.application.port.outbound.transcript_repository import TranscriptRepository
from agent_runtime.domain.conversation.transcript import Exchange, Transcript
from agent_runtime.domain.request.agent_request import AgentRequest


class TranscriptLog:
    def __init__(self, repository: TranscriptRepository, clock: Callable[[], datetime]) -> None:
        self._repository = repository
        self._clock = clock

    def exchange(self, request: AgentRequest) -> Exchange:
        return Exchange.asked(request.message, self._clock())

    async def keep(self, request: AgentRequest, exchange: Exchange) -> None:
        if request.owner is None:
            return
        saved = await self._repository.get(request.request_id)
        transcript = saved or Transcript.started(
            request.request_id, request.owner, request.message, exchange.asked_at
        )
        transcript.ensure_owned_by(request.owner)
        await self._repository.record(transcript.continued(exchange, self._clock()), exchange)
