from datetime import timedelta
from typing import cast

import httpx

from agent_runtime.adapter.inbound.web.stream.stream_agent_controller import (
    StreamAgentController,
)
from agent_runtime.domain.conversation.transcript import Exchange, Transcript
from agent_runtime.domain.event.turn_event import TurnEvent, TurnEventKind
from agent_runtime.domain.turn.answer import Answer
from agent_runtime.domain.turn.outcome import Outcome
from tests.bootstrap.application.fastapi.support import fastapi_api
from tests.support.conversations import NOW, InMemoryConversationMemory, InMemoryTranscripts
from tests.support.web import http_client

PLANNED = TurnEvent(TurnEventKind.FINISHED, answer=Answer("### Plan", Outcome.AWAITING_APPROVAL))
MINE = Transcript.started("c1", "a1b2", "plan dinner", NOW - timedelta(hours=1)).continued(
    Exchange.asked("plan dinner", NOW).after(PLANNED), NOW
)
THEIRS = Transcript.started("c2", "z9", "secret", NOW)


class NoModels:
    async def handle(self): ...


def _app(logger, transcripts: InMemoryTranscripts, memory: InMemoryConversationMemory):
    return fastapi_api(
        logger,
        lambda: cast(StreamAgentController, None),
        NoModels,
        transcripts=transcripts,
        memory=memory,
    )


def _transcripts() -> InMemoryTranscripts:
    transcripts = InMemoryTranscripts(MINE, THEIRS)
    transcripts.recorded["c1"] = [
        Exchange("plan dinner", NOW, (TurnEvent.failed("boom"),), stopped=True)
    ]
    return transcripts


async def test_a_person_lists_their_own_conversations(logger) -> None:
    async with http_client(_app(logger, _transcripts(), InMemoryConversationMemory())) as client:
        response = await client.get("/v1/conversations")

    assert response.status_code == 200
    assert response.json() == {
        "conversations": [
            {
                "id": "c1",
                "title": "plan dinner",
                "created_at": "2026-12-17T08:30:00Z",
                "updated_at": "2026-12-17T09:30:00Z",
                "outcome": "awaiting_approval",
            }
        ]
    }


async def test_a_conversation_replays_its_exchanges(logger) -> None:
    async with http_client(_app(logger, _transcripts(), InMemoryConversationMemory())) as client:
        response = await client.get("/v1/conversations/c1")

    assert response.status_code == 200
    assert response.json()["exchanges"] == [
        {
            "request": "plan dinner",
            "asked_at": "2026-12-17T09:30:00Z",
            "stopped": True,
            "events": [{"type": "error", "content": "boom", "metadata": {}}],
        }
    ]


async def test_someone_else_s_conversation_is_not_found(logger) -> None:
    async with http_client(_app(logger, _transcripts(), InMemoryConversationMemory())) as client:
        read = await client.get("/v1/conversations/c2")
        deleted = await client.delete("/v1/conversations/c2")

    assert (read.status_code, deleted.status_code) == (404, 404)
    assert read.json() == {"detail": "No conversation 'c2'"}


async def test_deleting_a_conversation_forgets_it(logger) -> None:
    transcripts, memory = _transcripts(), InMemoryConversationMemory()

    async with http_client(_app(logger, transcripts, memory)) as client:
        deleted = await client.delete("/v1/conversations/c1")
        listed = (await client.get("/v1/conversations")).json()

    assert deleted.status_code == 204
    assert listed == {"conversations": []}
    assert memory.forgotten == ["c1"]


async def test_conversations_need_a_bearer_token(logger) -> None:
    app = _app(logger, _transcripts(), InMemoryConversationMemory())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as anonymous:
        response = await anonymous.get("/v1/conversations")

    assert response.status_code == 401
