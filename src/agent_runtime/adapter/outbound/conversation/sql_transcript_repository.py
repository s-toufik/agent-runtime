import json
from datetime import datetime
from typing import Any

from pycraftcore.repository.port import AsyncTransactionalRepository

from agent_runtime.adapter.outbound.conversation.turn_event_codec import TurnEventCodec
from agent_runtime.domain.conversation.transcript import Exchange, Transcript
from agent_runtime.domain.turn.outcome import Outcome

TRANSCRIPTS: str = "conversation.transcript"
EXCHANGES: str = "conversation.exchange"
_COLUMNS: str = "id, owner, title, created_at, updated_at, outcome"


class SqlTranscriptRepository:
    def __init__(self, repository: AsyncTransactionalRepository, codec: TurnEventCodec) -> None:
        self._repository = repository
        self._codec = codec

    async def get(self, conversation_id: str) -> Transcript | None:
        rows = await self._repository.execute(
            f"SELECT {_COLUMNS} FROM {TRANSCRIPTS} WHERE id = %s", (conversation_id,)
        )
        return _to_transcript(rows[0]) if rows else None

    async def exchanges(self, conversation_id: str) -> tuple[Exchange, ...]:
        rows = await self._repository.execute(
            f"SELECT request, asked_at, events, stopped FROM {EXCHANGES} "
            "WHERE transcript_id = %s ORDER BY id",
            (conversation_id,),
        )
        return tuple(self._to_exchange(row) for row in rows)

    async def owned_by(self, owner: str) -> list[Transcript]:
        rows = await self._repository.execute(
            f"SELECT {_COLUMNS} FROM {TRANSCRIPTS} WHERE owner = %s ORDER BY updated_at DESC, id",
            (owner,),
        )
        return [_to_transcript(row) for row in rows]

    async def record(self, transcript: Transcript, exchange: Exchange) -> None:
        events = json.dumps([self._codec.encode(event) for event in exchange.events])
        async with self._repository.transaction() as transaction:
            await transaction.execute(
                f"INSERT INTO {TRANSCRIPTS} ({_COLUMNS}) VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (id) DO UPDATE "
                "SET updated_at = EXCLUDED.updated_at, outcome = EXCLUDED.outcome",
                (
                    transcript.id,
                    transcript.owner,
                    transcript.title,
                    transcript.created_at,
                    transcript.updated_at,
                    transcript.outcome.value if transcript.outcome else None,
                ),
            )
            await transaction.execute(
                f"INSERT INTO {EXCHANGES} (transcript_id, request, asked_at, events, stopped) "
                "VALUES (%s, %s, %s, %s::jsonb, %s)",
                (transcript.id, exchange.request, exchange.asked_at, events, exchange.stopped),
            )

    async def delete(self, conversation_id: str) -> None:
        await self._repository.execute(
            f"DELETE FROM {TRANSCRIPTS} WHERE id = %s", (conversation_id,)
        )

    async def delete_idle_since(self, cutoff: datetime) -> int:
        rows = await self._repository.execute(
            f"DELETE FROM {TRANSCRIPTS} WHERE updated_at < %s RETURNING id", (cutoff,)
        )
        return len(rows)

    def _to_exchange(self, row: dict[str, Any]) -> Exchange:
        decoded = (self._codec.decode(fields) for fields in _events(row["events"]))
        return Exchange(
            request=row["request"],
            asked_at=row["asked_at"],
            events=tuple(event for event in decoded if event is not None),
            stopped=bool(row["stopped"]),
        )


def _events(value: Any) -> list[dict[str, Any]]:
    events = json.loads(value) if isinstance(value, str) else value
    return [fields for fields in events or [] if isinstance(fields, dict)]


def _to_transcript(row: dict[str, Any]) -> Transcript:
    return Transcript(
        id=row["id"],
        owner=row["owner"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        outcome=Outcome(row["outcome"]) if row["outcome"] else None,
    )
