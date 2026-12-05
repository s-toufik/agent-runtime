from typing import Any, cast

from a2a.server.cluster.database_event_stream import DatabaseTaskEventStream
from a2a.server.cluster.database_task_store import VersionedDatabaseTaskStore
from a2a.server.models import TaskModel, create_task_model
from a2a.server.owner_resolver import resolve_user_scope
from a2a.server.tasks.database_task_store import DatabaseTaskStore
from sqlalchemy.ext.asyncio import AsyncEngine

SDK_TABLE: str = "tasks"
_TASK_MODELS: dict[str, Any] = {SDK_TABLE: TaskModel}


def database_task_store(engine: AsyncEngine, table: str) -> VersionedDatabaseTaskStore:
    store = VersionedDatabaseTaskStore(engine, table_name=SDK_TABLE)
    cast(DatabaseTaskStore, store.as_task_store).task_model = task_model(table)
    return store


def database_task_event_stream(engine: AsyncEngine) -> DatabaseTaskEventStream:
    return DatabaseTaskEventStream(engine, owner_resolver=resolve_user_scope)


def task_model(table: str) -> Any:
    if table not in _TASK_MODELS:
        _TASK_MODELS[table] = create_task_model(table)
    return _TASK_MODELS[table]
