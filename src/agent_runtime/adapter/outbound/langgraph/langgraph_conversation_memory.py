from datetime import datetime
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from psycopg_pool import AsyncConnectionPool

IDLE_THREADS: str = (
    "SELECT thread_id FROM checkpoints WHERE checkpoint_ns = '' "
    "GROUP BY thread_id HAVING max(checkpoint ->> 'ts') < %s"
)


class LangGraphConversationMemory:
    def __init__(self, saver: BaseCheckpointSaver[Any], pool: AsyncConnectionPool[Any]) -> None:
        self._saver = saver
        self._pool = pool

    async def idle_since(self, cutoff: datetime) -> list[str]:
        async with self._pool.connection() as connection:
            cursor = await connection.execute(IDLE_THREADS, (cutoff.isoformat(),))
            return [str(_thread(row)) for row in await cursor.fetchall()]

    async def forget(self, conversation_id: str) -> None:
        await self._saver.adelete_thread(conversation_id)


def _thread(row: Any) -> Any:
    return row["thread_id"] if isinstance(row, dict) else row[0]
