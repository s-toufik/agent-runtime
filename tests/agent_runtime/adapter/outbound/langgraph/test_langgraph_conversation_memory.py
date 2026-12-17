from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, cast

from agent_runtime.adapter.outbound.langgraph.langgraph_conversation_memory import (
    IDLE_THREADS,
    LangGraphConversationMemory,
)

CUTOFF = datetime(2026, 12, 10, tzinfo=UTC)


class Rows:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    async def fetchall(self) -> list[Any]:
        return self._rows


class Connection:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows
        self.queries: list[tuple[str, tuple[Any, ...]]] = []

    async def execute(self, query: str, params: tuple[Any, ...]) -> Rows:
        self.queries.append((query, params))
        return Rows(self.rows)


class Pool:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    @asynccontextmanager
    async def connection(self):
        yield self._connection


class Saver:
    def __init__(self) -> None:
        self.deleted: list[str] = []

    async def adelete_thread(self, thread_id: str) -> None:
        self.deleted.append(thread_id)


def _memory(connection: Connection, saver: Saver) -> LangGraphConversationMemory:
    return LangGraphConversationMemory(cast(Any, saver), cast(Any, Pool(connection)))


async def test_threads_without_a_checkpoint_since_the_cutoff_are_idle() -> None:
    connection = Connection([{"thread_id": "t1"}, ("t2",)])

    idle = await _memory(connection, Saver()).idle_since(CUTOFF)

    assert idle == ["t1", "t2"]
    assert connection.queries == [(IDLE_THREADS, (CUTOFF.isoformat(),))]


async def test_forgetting_a_conversation_deletes_its_thread() -> None:
    saver = Saver()

    await _memory(Connection([]), saver).forget("t1")

    assert saver.deleted == ["t1"]
