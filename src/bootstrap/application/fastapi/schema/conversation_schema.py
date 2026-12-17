from datetime import datetime

from pydantic import BaseModel

from agent_runtime.adapter.inbound.web.stream.replay_presenter import ReplayPresenter
from agent_runtime.adapter.inbound.web.stream.schema.replayed_event_schema import (
    ReplayedEventSchema,
)
from agent_runtime.domain.conversation.transcript import Exchange, Transcript
from agent_runtime.domain.turn.outcome import Outcome

REPLAY: ReplayPresenter = ReplayPresenter()


class ConversationSummarySchema(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    outcome: Outcome | None

    @classmethod
    def from_domain(cls, transcript: Transcript) -> ConversationSummarySchema:
        return cls(
            id=transcript.id,
            title=transcript.title,
            created_at=transcript.created_at,
            updated_at=transcript.updated_at,
            outcome=transcript.outcome,
        )


class ConversationListSchema(BaseModel):
    conversations: list[ConversationSummarySchema]

    @classmethod
    def from_domain(cls, transcripts: list[Transcript]) -> ConversationListSchema:
        return cls(conversations=[ConversationSummarySchema.from_domain(t) for t in transcripts])


class ExchangeSchema(BaseModel):
    request: str
    asked_at: datetime
    stopped: bool
    events: list[ReplayedEventSchema]

    @classmethod
    def from_domain(cls, exchange: Exchange) -> ExchangeSchema:
        return cls(
            request=exchange.request,
            asked_at=exchange.asked_at,
            stopped=exchange.stopped,
            events=REPLAY.present(exchange.events),
        )


class ConversationSchema(ConversationSummarySchema):
    exchanges: list[ExchangeSchema]

    @classmethod
    def from_transcript(cls, transcript: Transcript) -> ConversationSchema:
        return cls(
            id=transcript.id,
            title=transcript.title,
            created_at=transcript.created_at,
            updated_at=transcript.updated_at,
            outcome=transcript.outcome,
            exchanges=[ExchangeSchema.from_domain(exchange) for exchange in transcript.exchanges],
        )
