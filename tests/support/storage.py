from dataclasses import replace
from datetime import timedelta
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from pycraftcore.application_configuration import ApplicationConfiguration
from pycraftcore.logger.port import Logger
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import StaticPool

from bootstrap.di.storage_di import A2A_TASKS_POSTGRESQL, AGENT_PLACEHOLDER, A2aTaskStorage
from tests.support.conversations import InMemoryConversationMemory, InMemoryTranscripts


class InMemoryStorage:
    def __init__(
        self, configuration: ApplicationConfiguration, logger: Logger, register: Any, agent: str
    ) -> None:
        self._configuration = configuration
        self._agent = agent.replace("-", "_")
        self._saver = InMemorySaver()
        self._transcripts = InMemoryTranscripts()
        self._memory = InMemoryConversationMemory()
        self._engine: AsyncEngine | None = None

    async def checkpointer(self) -> InMemorySaver:
        return self._saver

    async def conversation_memory(self) -> InMemoryConversationMemory:
        return self._memory

    async def transcripts(self) -> InMemoryTranscripts:
        return self._transcripts

    def conversation_ttl(self) -> timedelta | None:
        return None

    async def a2a_tasks(self) -> A2aTaskStorage:
        if self._engine is None:
            self._engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        operation = self._configuration.operation.database(A2A_TASKS_POSTGRESQL)
        named = {
            role: name.replace(AGENT_PLACEHOLDER, self._agent)
            for role, name in operation.collections.items()
        }
        return A2aTaskStorage(self._engine, replace(operation, collections=named))

    async def close(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
