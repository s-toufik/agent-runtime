from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pycraftcore.application_configuration import ApplicationConfiguration
from pycraftcore.application_configuration.model import DatabaseOperation
from pycraftcore.logger.port import Logger
from pycraftcore.repository.adapter import (
    PostgresEngineBuilder,
    PostgresRepositoryFactory,
    PostgresSettingsMapper,
    SqlAlchemyRepositoryFactory,
)
from pycraftcore.repository.port import AsyncRepositoryFactory
from sqlalchemy.ext.asyncio import AsyncEngine

from agent_runtime.adapter.outbound.conversation.sql_transcript_repository import (
    SqlTranscriptRepository,
)
from agent_runtime.adapter.outbound.conversation.turn_event_codec import TurnEventCodec
from agent_runtime.adapter.outbound.langgraph.langgraph_conversation_memory import (
    LangGraphConversationMemory,
)
from bootstrap.di.storage_unavailable_exception import StorageUnavailableException

CONVERSATION_POSTGRESQL: str = "conversation_postgresql"
A2A_TASKS_POSTGRESQL: str = "a2a_tasks_postgresql"
AGENT_PLACEHOLDER: str = "{agent}"
CHECKPOINT_CONNECTION: dict[str, Any] = {
    "autocommit": True,
    "prepare_threshold": 0,
    "row_factory": dict_row,
}

Register = Callable[[AsyncRepositoryFactory], AsyncRepositoryFactory]


@dataclass(frozen=True, slots=True)
class A2aTaskStorage:
    engine: AsyncEngine
    operation: DatabaseOperation


class StorageDI:
    def __init__(
        self,
        configuration: ApplicationConfiguration,
        logger: Logger,
        register: Register,
        agent: str,
    ) -> None:
        self._configuration = configuration
        self._logger = logger
        self._register = register
        self._agent = agent.replace("-", "_")
        self._pool: AsyncConnectionPool[Any] | None = None
        self._saver: AsyncPostgresSaver | None = None

    async def checkpointer(self) -> AsyncPostgresSaver:
        if self._saver is None:
            saver = AsyncPostgresSaver(await self._checkpoint_pool())
            await saver.setup()
            self._saver = saver
            self._logger.info("Conversations are kept in PostgreSQL")
        return self._saver

    async def conversation_memory(self) -> LangGraphConversationMemory:
        return LangGraphConversationMemory(await self.checkpointer(), await self._checkpoint_pool())

    async def transcripts(self) -> SqlTranscriptRepository:
        operation = self._operation(CONVERSATION_POSTGRESQL)
        factory = PostgresRepositoryFactory(PostgresSettingsMapper(operation)())
        try:
            repository = await factory.connect()
        except Exception as exception:
            await factory.disconnect()
            raise StorageUnavailableException(
                f"PostgreSQL '{operation.name}' unavailable: {exception}"
            ) from exception
        self._register(factory)
        return SqlTranscriptRepository(repository, TurnEventCodec())

    def conversation_ttl(self) -> timedelta | None:
        ttl: int | None = self._operation(CONVERSATION_POSTGRESQL).ttl
        if ttl is None:
            self._logger.info("Conversations have no ttl: kept")
            return None
        return timedelta(seconds=ttl)

    async def a2a_tasks(self) -> A2aTaskStorage:
        operation = self._operation(A2A_TASKS_POSTGRESQL)
        factory = SqlAlchemyRepositoryFactory(
            PostgresEngineBuilder(PostgresSettingsMapper(operation)())
        )
        try:
            await factory.ping()
        except Exception as exception:
            await factory.disconnect()
            raise StorageUnavailableException(
                f"PostgreSQL '{operation.name}' unavailable: {exception}"
            ) from exception
        self._register(factory)
        self._logger.info("A2A tasks are kept in PostgreSQL")
        return A2aTaskStorage(await factory.connection(), operation)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
            self._saver = None

    async def _checkpoint_pool(self) -> AsyncConnectionPool[Any]:
        if self._pool is not None:
            return self._pool
        operation = self._operation(CONVERSATION_POSTGRESQL)
        settings = PostgresSettingsMapper(operation)()
        pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
            settings.conninfo,
            min_size=settings.min_pool_size,
            max_size=settings.max_pool_size,
            kwargs=CHECKPOINT_CONNECTION,
            open=False,
        )
        try:
            await pool.open(wait=True, timeout=float(settings.connect_timeout))
        except Exception as exception:
            await pool.close()
            raise StorageUnavailableException(
                f"PostgreSQL '{operation.name}' unavailable: {exception}"
            ) from exception
        self._pool = pool
        return pool

    def _operation(self, name: str) -> DatabaseOperation:
        operation: DatabaseOperation = self._configuration.operation.database(name)
        return replace(
            operation,
            database=self._named(operation.database),
            collections={role: self._named(name) for role, name in operation.collections.items()},
        )

    def _named(self, name: str) -> str:
        return name.replace(AGENT_PLACEHOLDER, self._agent)
