import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.server.cluster.task_store import VersionedTaskStore
from a2a.server.context import ServerCallContext
from a2a.types.a2a_pb2 import ListTasksRequest, SubscribeToTaskRequest, TaskState
from pycraftcore.a2a import A2aTaskState
from pycraftcore.a2a.adapter import TaskReading
from pycraftcore.application_configuration.enum import ConnectorType
from pycraftcore.application_configuration.enum.operation_type import OperationType
from pycraftcore.application_configuration.model import DatabaseConnector, DatabaseOperation
from pycraftcore.authentication.model.no_auth import NoAuth
from pycraftcore.logger.port import Logger
from sqlalchemy.ext.asyncio import create_async_engine

from agent_runtime.adapter.outbound.agent.a2a.a2a_peer_agents import A2aPeerAgents
from agent_runtime.adapter.outbound.agent.a2a.peer_progress import peer_progress
from agent_runtime.adapter.outbound.event.queue_turn_event_stream import QueueTurnEventStream
from agent_runtime.adapter.outbound.llm.enum.answer_delivery import AnswerDelivery
from agent_runtime.application.use_case.run_a2a_task import RunA2aTask
from agent_runtime.domain.agent.peer_reply import PeerRequest
from agent_runtime.domain.event.progress import Progress
from agent_runtime.domain.event.turn_event import TurnEvent
from agent_runtime.domain.tool.tool_call import ToolCall
from bootstrap.configuration.a2a_settings import A2aSettings
from bootstrap.configuration.server_parameters import ServerParameters
from bootstrap.di.a2a_di import A2aDI
from bootstrap.di.storage_di import A2aTaskStorage
from tests.bootstrap.application.fastapi.support import a2a_connector, fastapi_api
from tests.support.a2a import Models, finished
from tests.support.agents import AGENT
from tests.support.web import running_server

CONVERSATION = "0f6c2a8e-3b1d-4c55-9a77-2e4b8d1f6a90"
CONTEXT = ServerCallContext()
PARAMETERS = ServerParameters(
    max_concurrent_streams=3, answer_delivery=AnswerDelivery.STREAM, storage_fallback=True
)
OPERATION = DatabaseOperation(
    name="a2a_tasks_sqlite",
    type=OperationType.database,
    connector=DatabaseConnector(
        name="sqlite", type=ConnectorType.database, auth=NoAuth(), engine="sqlite", host="", port=0
    ),
    database="a2a_tasks",
    collections={"tasks": "tasks_coding"},
    ttl=None,
)


class SteadyUseCase:
    def __init__(self, steps: int = 30, pause: float = 0.05) -> None:
        self._steps = steps
        self._pause = pause
        self.started = asyncio.Event()
        self.cancelled = asyncio.Event()

    async def handle(self, request, events) -> None:
        self.started.set()
        try:
            for index in range(self._steps):
                call = ToolCall(f"call-{index}", "work", {})
                await events.publish(TurnEvent.progressed(Progress.tool_started(call)))
                await asyncio.sleep(self._pause)
            await events.publish(finished("done"))
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        finally:
            await events.complete()


class Replica:
    def __init__(self, database: Path, logger: Logger) -> None:
        self.work = SteadyUseCase()
        self.storage = A2aTaskStorage(
            create_async_engine(f"sqlite+aiosqlite:///{database}"), OPERATION
        )
        run_task = RunA2aTask(self.work, QueueTurnEventStream, Models())
        self._store: VersionedTaskStore | None = None
        self._a2a = A2aDI(
            AGENT,
            "1.2.3",
            PARAMETERS,
            A2aSettings(url=""),
            logger,
            run_task=lambda: run_task,
            task_store=lambda: self.store,
            event_stream=lambda: self._stream,
        )
        self.app = fastapi_api(logger, lambda: None, Models, a2a=self._a2a.request_handler)

    @property
    def store(self) -> VersionedTaskStore:
        assert self._store is not None
        return self._store

    async def boot(self) -> None:
        self._store = await self._a2a.task_store(self.storage)
        self._stream = await self._a2a.event_stream(self.storage)

    async def task_id(self) -> str:
        async with asyncio.timeout(5):
            while not (listed := await self.store.list(ListTasksRequest(), CONTEXT)).tasks:
                await asyncio.sleep(0.05)
        return listed.tasks[0].id

    async def state(self, task_id: str) -> int:
        stored = await self.store.get(task_id, CONTEXT)
        assert stored is not None
        return stored.task.status.state


class Through(httpx.AsyncBaseTransport):
    def __init__(self, replica: str, method: bytes) -> None:
        self._inner = httpx.AsyncHTTPTransport()
        self._replica = httpx.URL(replica)
        self._method = method

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self._method in await request.aread():
            request.url = request.url.copy_with(host=self._replica.host, port=self._replica.port)
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


@pytest.fixture
async def replicas(tmp_path, logger) -> AsyncIterator[tuple[Replica, Replica]]:
    owner, other = Replica(tmp_path / "tasks.db", logger), Replica(tmp_path / "tasks.db", logger)
    for replica in (owner, other):
        await replica.boot()
    yield owner, other
    for replica in (owner, other):
        await replica.storage.engine.dispose()


async def _asked(peers: A2aPeerAgents, owner: Replica) -> asyncio.Task:
    asking = asyncio.create_task(peers.ask(PeerRequest("coding", "work", CONVERSATION, "m")))
    await asyncio.wait_for(owner.work.started.wait(), 5)
    return asking


async def test_a_cancel_that_reaches_another_replica_stops_the_turn_where_it_runs(
    replicas, logger
) -> None:
    owner, other = replicas
    async with running_server(owner.app) as owner_url, running_server(other.app) as other_url:
        peers = A2aPeerAgents(
            {"coding": a2a_connector(owner_url)},
            logger,
            http_client=lambda _: httpx.AsyncClient(
                transport=Through(other_url, b'"CancelTask"'), timeout=5
            ),
        )
        asking = await _asked(peers, owner)
        task_id = await owner.task_id()

        asking.cancel()
        await asyncio.gather(asking, return_exceptions=True)

        await asyncio.wait_for(owner.work.cancelled.wait(), 5)
        await peers.close()
    assert not other.work.started.is_set()
    assert await other.state(task_id) == TaskState.TASK_STATE_CANCELED


async def test_a_task_followed_from_another_replica_streams_what_its_turn_publishes(
    replicas, logger
) -> None:
    owner, other = replicas
    async with running_server(owner.app) as owner_url, running_server(other.app) as other_url:
        peers = A2aPeerAgents({"coding": a2a_connector(owner_url)}, logger)
        asking = await _asked(peers, owner)
        task_id = await owner.task_id()
        async with httpx.AsyncClient(timeout=5) as http:
            card = await A2ACardResolver(http, other_url).get_agent_card()
            client = await create_client(card, client_config=ClientConfig(httpx_client=http))
            reading = TaskReading()
            calls = [
                progress.call_id
                async for response in client.subscribe(SubscribeToTaskRequest(id=task_id))
                if (update := reading.read(response)) is not None
                and (progress := peer_progress(update)) is not None
            ]
        await asking
        await peers.close()
    assert not other.work.started.is_set()
    assert reading.state is A2aTaskState.COMPLETED
    assert calls and calls[-1] == "call-29"
