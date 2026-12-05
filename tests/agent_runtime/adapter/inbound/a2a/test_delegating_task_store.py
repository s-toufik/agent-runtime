from collections.abc import AsyncIterator

import pytest
from a2a.server.cluster.task_store import (
    ConcurrentTaskModificationError,
    LegacyTaskStoreAdapter,
    VersionedTaskStore,
)
from a2a.server.cluster.version import TaskVersion
from a2a.server.context import ServerCallContext
from a2a.server.tasks import InMemoryTaskStore
from a2a.types.a2a_pb2 import ListTasksRequest, Task, TaskState, TaskStatus
from sqlalchemy.ext.asyncio import create_async_engine

from agent_runtime.adapter.inbound.a2a.database_task_store import database_task_store
from agent_runtime.adapter.inbound.a2a.delegating_task_store import DelegatingTaskStore

CONTEXT = ServerCallContext()


def _task(state: TaskState = TaskState.TASK_STATE_WORKING) -> Task:
    return Task(id="t1", context_id="c1", status=TaskStatus(state=state))


async def _save(store: VersionedTaskStore, task: Task, prev_version: TaskVersion) -> TaskVersion:
    return await store.save(task, event=task, prev=None, prev_version=prev_version, context=CONTEXT)


@pytest.fixture
async def versioned() -> AsyncIterator[VersionedTaskStore]:
    engine = create_async_engine("sqlite+aiosqlite://")
    store = database_task_store(engine, "tasks")
    await store.initialize()
    yield store
    await engine.dispose()


async def test_every_call_reaches_the_store_it_is_given(versioned) -> None:
    store = DelegatingTaskStore(lambda: versioned)

    version = await _save(store, _task(), TaskVersion.MISSING)
    stored = await store.get("t1", CONTEXT)
    listed = await store.list(ListTasksRequest(), CONTEXT)
    await store.delete("t1", CONTEXT)

    assert stored is not None and stored.version == version
    assert [task.id for task in listed.tasks] == ["t1"]
    assert await versioned.get("t1", CONTEXT) is None


async def test_a_write_from_a_stale_version_is_refused(versioned) -> None:
    store = DelegatingTaskStore(lambda: versioned)
    first = await _save(store, _task(), TaskVersion.MISSING)
    await _save(store, _task(), first)

    with pytest.raises(ConcurrentTaskModificationError):
        await _save(store, _task(TaskState.TASK_STATE_COMPLETED), first)


async def test_a_cancel_written_elsewhere_makes_the_running_writer_s_next_save_fail(
    versioned,
) -> None:
    store = DelegatingTaskStore(lambda: versioned)
    running = await _save(store, _task(), TaskVersion.MISSING)
    await _save(store, _task(TaskState.TASK_STATE_CANCELED), TaskVersion.MISSING)

    with pytest.raises(ConcurrentTaskModificationError):
        await _save(store, _task(TaskState.TASK_STATE_COMPLETED), running)
    stored = await store.get("t1", CONTEXT)
    assert stored is not None and stored.task.status.state == TaskState.TASK_STATE_CANCELED


async def test_the_store_is_asked_for_at_each_call_not_when_built() -> None:
    stores: list[LegacyTaskStoreAdapter] = []
    store = DelegatingTaskStore(lambda: stores[-1])
    stores.append(LegacyTaskStoreAdapter(InMemoryTaskStore()))

    await _save(store, _task(), TaskVersion.MISSING)

    assert await stores[0].get("t1", CONTEXT) is not None


async def test_a_store_that_is_not_ready_says_so() -> None:
    def not_booted():
        raise RuntimeError("The agent container is not booted")

    with pytest.raises(RuntimeError, match="not booted"):
        await DelegatingTaskStore(not_booted).get("t1", CONTEXT)
