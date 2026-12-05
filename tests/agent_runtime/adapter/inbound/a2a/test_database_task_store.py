from a2a.server.cluster.database_event_stream import DatabaseTaskEventStream
from sqlalchemy.ext.asyncio import create_async_engine

from agent_runtime.adapter.inbound.a2a.database_task_store import (
    database_task_event_stream,
    database_task_store,
)


def test_a_table_can_back_several_stores_in_one_process(tmp_path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'tasks.db'}")

    first = database_task_store(engine, "tasks_reused")
    second = database_task_store(engine, "tasks_reused")

    assert first.as_task_store.task_model is second.as_task_store.task_model
    assert first.as_task_store.task_model.__tablename__ == "tasks_reused"


def test_the_sdk_s_own_table_keeps_its_model(tmp_path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'tasks.db'}")

    store = database_task_store(engine, "tasks")

    assert store.as_task_store.task_model.__tablename__ == "tasks"


async def test_each_agent_has_its_task_table_and_shares_the_versions_and_the_event_log() -> None:
    engine = create_async_engine("sqlite+aiosqlite://")

    for table in ("tasks_coding", "tasks_writer"):
        await database_task_store(engine, table).initialize()

    async with engine.connect() as connection:
        rows = await connection.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in rows}
    assert {"tasks_coding", "tasks_writer", "task_versions", "task_events"} <= tables
    await engine.dispose()


def test_the_event_stream_reads_the_event_log_of_the_same_database() -> None:
    engine = create_async_engine("sqlite+aiosqlite://")

    assert isinstance(database_task_event_stream(engine), DatabaseTaskEventStream)
