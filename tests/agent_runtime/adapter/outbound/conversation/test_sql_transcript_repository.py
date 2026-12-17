import json
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from agent_runtime.adapter.outbound.conversation.sql_transcript_repository import (
    SqlTranscriptRepository,
)
from agent_runtime.adapter.outbound.conversation.turn_event_codec import TurnEventCodec
from agent_runtime.domain.conversation.transcript import Exchange, Transcript
from agent_runtime.domain.event.turn_event import TurnEvent
from agent_runtime.domain.turn.outcome import Outcome
from tests.support.recording_database import (
    RecordingDatabase,
    RecordingTransactionalDatabase,
)

AT = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
ROW: dict[str, Any] = {
    "id": "c1",
    "owner": "a1b2",
    "title": "plan dinner",
    "created_at": AT,
    "updated_at": AT + timedelta(minutes=2),
    "outcome": "answered",
}


def _repository(database: RecordingDatabase) -> SqlTranscriptRepository:
    return SqlTranscriptRepository(cast(Any, database), TurnEventCodec())


async def test_a_transcript_is_read_by_its_id() -> None:
    database = RecordingDatabase([ROW])

    transcript = await _repository(database).get("c1")

    assert transcript == Transcript(
        "c1", "a1b2", "plan dinner", AT, AT + timedelta(minutes=2), Outcome.ANSWERED
    )
    assert database.statements == [
        (
            "SELECT id, owner, title, created_at, updated_at, outcome "
            "FROM conversation.transcript WHERE id = %s",
            ("c1",),
        )
    ]


async def test_a_missing_transcript_reads_as_none() -> None:
    assert await _repository(RecordingDatabase([])).get("c1") is None


async def test_a_person_s_transcripts_are_listed_most_recent_first() -> None:
    database = RecordingDatabase([ROW])

    listed = await _repository(database).owned_by("a1b2")

    assert [transcript.id for transcript in listed] == ["c1"]
    query, parameters = database.statements[0]
    assert query.endswith("WHERE owner = %s ORDER BY updated_at DESC, id")
    assert parameters == ("a1b2",)


async def test_recording_upserts_the_transcript_and_appends_the_exchange_together() -> None:
    database = RecordingTransactionalDatabase()
    transcript = Transcript.started("c1", "a1b2", "plan dinner", AT)
    exchange = Exchange("plan dinner", AT, (TurnEvent.failed("boom"),), stopped=True)

    await _repository(database).record(transcript, exchange)

    assert database.transactions == 1
    (upsert, upserted), (append, appended) = database.statements
    assert upsert.endswith(
        "ON CONFLICT (id) DO UPDATE SET updated_at = EXCLUDED.updated_at, "
        "outcome = EXCLUDED.outcome"
    )
    assert upserted == ("c1", "a1b2", "plan dinner", AT, AT, None)
    assert "%s::jsonb" in append
    assert appended[:3] == ("c1", "plan dinner", AT) and appended[4] is True
    assert json.loads(appended[3]) == [{"kind": "failed", "error": "boom"}]


async def test_exchanges_are_read_in_order_and_their_events_decoded() -> None:
    events = [{"kind": "failed", "error": "boom"}, {"kind": "unknown"}]
    database = RecordingDatabase(
        [
            {"request": "hi", "asked_at": AT, "events": events, "stopped": False},
            {"request": "again", "asked_at": AT, "events": json.dumps([]), "stopped": True},
        ]
    )

    exchanges = await _repository(database).exchanges("c1")

    assert exchanges == (
        Exchange("hi", AT, (TurnEvent.failed("boom"),)),
        Exchange("again", AT, (), stopped=True),
    )
    assert database.statements[0][0].endswith("WHERE transcript_id = %s ORDER BY id")


async def test_deleting_a_transcript_takes_its_exchanges_by_cascade() -> None:
    database = RecordingDatabase()

    await _repository(database).delete("c1")

    assert database.statements == [("DELETE FROM conversation.transcript WHERE id = %s", ("c1",))]


async def test_idle_transcripts_are_deleted_and_counted() -> None:
    database = RecordingDatabase([{"id": "c1"}, {"id": "c2"}])

    removed = await _repository(database).delete_idle_since(AT)

    assert removed == 2
    assert database.statements == [
        ("DELETE FROM conversation.transcript WHERE updated_at < %s RETURNING id", (AT,))
    ]
