from dataclasses import dataclass, field, replace
from datetime import datetime

from agent_runtime.domain.event.turn_event import TurnEvent, TurnEventKind
from agent_runtime.domain.exception.conversation_not_found_exception import (
    ConversationNotFoundException,
)
from agent_runtime.domain.turn.outcome import Outcome

TITLE_LENGTH: int = 60
UNTITLED: str = "New conversation"
REPLAYED_KINDS: frozenset[TurnEventKind] = frozenset(
    {TurnEventKind.PROGRESS, TurnEventKind.FINISHED, TurnEventKind.FAILED}
)


@dataclass(frozen=True, slots=True)
class Exchange:
    request: str
    asked_at: datetime
    events: tuple[TurnEvent, ...] = field(default_factory=tuple)
    stopped: bool = False

    @classmethod
    def asked(cls, request: str, at: datetime) -> Exchange:
        return cls(request, at)

    def after(self, event: TurnEvent) -> Exchange:
        if event.kind not in REPLAYED_KINDS:
            return self
        return replace(self, events=(*self.events, event))

    def interrupted(self) -> Exchange:
        return replace(self, stopped=True)

    @property
    def outcome(self) -> Outcome | None:
        finished = [event for event in self.events if event.kind is TurnEventKind.FINISHED]
        answer = finished[-1].answer if finished else None
        return answer.outcome if answer else None


@dataclass(frozen=True, slots=True)
class Transcript:
    id: str
    owner: str
    title: str
    created_at: datetime
    updated_at: datetime
    outcome: Outcome | None = None
    exchanges: tuple[Exchange, ...] = field(default_factory=tuple)

    @classmethod
    def started(cls, conversation_id: str, owner: str, request: str, at: datetime) -> Transcript:
        return cls(conversation_id, owner, _title(request), at, at)

    def continued(self, exchange: Exchange, at: datetime) -> Transcript:
        return replace(self, updated_at=at, outcome=exchange.outcome)

    def with_exchanges(self, exchanges: tuple[Exchange, ...]) -> Transcript:
        return replace(self, exchanges=exchanges)

    def is_owned_by(self, owner: str) -> bool:
        return self.owner == owner

    def ensure_owned_by(self, owner: str) -> None:
        if not self.is_owned_by(owner):
            raise ConversationNotFoundException(self.id)


def _title(request: str) -> str:
    lines = request.strip().splitlines()
    line = lines[0].strip() if lines else ""
    if not line:
        return UNTITLED
    return line if len(line) <= TITLE_LENGTH else f"{line[:TITLE_LENGTH].rstrip()}…"
