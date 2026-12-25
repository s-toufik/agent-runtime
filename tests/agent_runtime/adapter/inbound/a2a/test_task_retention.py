import asyncio
from datetime import UTC, datetime, timedelta

from a2a.server.cluster.version import TaskVersion
from a2a.server.context import ServerCallContext
from a2a.server.models import TaskEventModel, TaskVersionModel
from a2a.types.a2a_pb2 import Task, TaskState, TaskStatus
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from agent_runtime.adapter.inbound.a2a.database_task_store import database_task_store, task_model
from agent_runtime.adapter.inbound.a2a.task_retention import TaskRetention

CONTEXT = ServerCallContext()


def _task(task_id: str, age: timedelta) -> Task:
    timestamp = Timestamp()
    timestamp.FromDatetime(datetime.now(UTC) - age)
    status = TaskStatus(state=TaskState.TASK_STATE_COMPLETED, timestamp=timestamp)
    return Task(id=task_id, context_id="c1", status=status)


async def _store(*tasks: Task):
    engine = create_async_engine("sqlite+aiosqlite://")
    store = database_task_store(engine, "tasks")
    await store.initialize()
    for task in tasks:
        await store.save(
            task, event=task, prev=None, prev_version=TaskVersion.MISSING, context=CONTEXT
        )
    return engine, store


async def _logged(engine, model) -> list[str]:
    async with engine.connect() as connection:
        rows = await connection.execute(select(model.task_id).order_by(model.task_id))
        return [row[0] for row in rows]


async def test_tasks_older_than_the_ttl_are_removed_and_newer_ones_kept(logger) -> None:
    engine, store = await _store(
        _task("old", timedelta(days=8)), _task("recent", timedelta(days=1))
    )

    removed = await TaskRetention(engine, task_model("tasks"), timedelta(days=7), logger).purge()

    assert removed == 1
    assert await store.get("old", CONTEXT) is None
    assert await store.get("recent", CONTEXT) is not None
    await engine.dispose()


async def test_the_versions_and_events_of_removed_tasks_go_with_them(logger) -> None:
    engine, _ = await _store(_task("old", timedelta(days=8)), _task("recent", timedelta(days=1)))

    await TaskRetention(engine, task_model("tasks"), timedelta(days=7), logger).purge()

    assert await _logged(engine, TaskVersionModel) == ["recent"]
    assert await _logged(engine, TaskEventModel) == ["recent"]
    await engine.dispose()


async def test_the_cleanup_keeps_running_after_a_failure(logger) -> None:
    engine = create_async_engine("sqlite+aiosqlite://")
    retention = TaskRetention(
        engine,
        task_model("tasks"),
        timedelta(days=7),
        logger,
        interval=timedelta(0),
    )

    running = asyncio.create_task(retention.run())
    while len(logger.messages("warning")) < 2:
        await asyncio.sleep(0.01)
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)

    assert all("cleanup failed" in message for message in logger.messages("warning"))
    await engine.dispose()
