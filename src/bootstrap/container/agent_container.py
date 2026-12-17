import asyncio
from collections.abc import Coroutine
from contextlib import suppress
from functools import cached_property
from typing import Any

from a2a.server.cluster.event_stream import TaskEventStream
from a2a.server.cluster.task_store import VersionedTaskStore
from a2a.server.request_handlers import RequestHandler
from a2a.types.a2a_pb2 import AgentCard
from pycraftcore.application_configuration import ApplicationConfiguration
from pycraftcore.application_configuration.model import AsgiServer
from pycraftcore.jwt import TokenVerifier
from pycraftcore.logger.port import Logger
from pycraftcore.web.actuator import Actuator

from agent_runtime.adapter.inbound.conversation.conversation_retention import (
    ConversationRetention,
)
from agent_runtime.adapter.inbound.web.stream.stream_agent_controller import (
    StreamAgentController,
)
from agent_runtime.adapter.outbound.event.queue_turn_event_stream import QueueTurnEventStream
from agent_runtime.application.port.inbound.delete_conversation_port import (
    DeleteConversationPort,
)
from agent_runtime.application.port.inbound.describe_a2a_options_port import (
    DescribeA2aOptionsPort,
)
from agent_runtime.application.port.inbound.get_activity_port import GetActivityPort
from agent_runtime.application.port.inbound.get_conversation_port import GetConversationPort
from agent_runtime.application.port.inbound.list_agents_port import ListAgentsPort
from agent_runtime.application.port.inbound.list_conversations_port import (
    ListConversationsPort,
)
from agent_runtime.application.port.inbound.list_models_port import ListModelsPort
from agent_runtime.application.port.inbound.run_a2a_task_port import RunA2aTaskPort
from agent_runtime.application.use_case.delete_conversation import DeleteConversation
from agent_runtime.application.use_case.describe_a2a_options import DescribeA2aOptions
from agent_runtime.application.use_case.get_conversation import GetConversation
from agent_runtime.application.use_case.list_agents import ListAgents
from agent_runtime.application.use_case.list_conversations import ListConversations
from agent_runtime.application.use_case.open_conversation import OpenConversation
from agent_runtime.application.use_case.purge_conversations import PurgeConversations
from agent_runtime.application.use_case.run_a2a_task import RunA2aTask
from agent_runtime.domain.agent.agent import Agent
from bootstrap.application.application_metadata import (
    APPLICATION_AUTHORS,
    APPLICATION_NAME,
    APPLICATION_VERSION,
)
from bootstrap.configuration.a2a_settings import A2aSettings
from bootstrap.di.a2a_di import A2aDI
from bootstrap.di.agent_di import AgentDI
from bootstrap.di.clock import utc_now

NOT_BOOTED: str = "The agent container is not booted"
A2A_OPERATION: str = "a2a"


class AgentContainer(AgentDI):
    _ready: bool = False
    _stream_agent_controller: StreamAgentController | None = None
    _run_a2a_task: RunA2aTaskPort | None = None
    _list_conversations: ListConversationsPort | None = None
    _get_conversation: GetConversationPort | None = None
    _delete_conversation: DeleteConversationPort | None = None
    _a2a_task_store: VersionedTaskStore | None = None
    _a2a_event_stream: TaskEventStream | None = None

    @property
    def logging(self) -> Logger:
        return self._logging

    @property
    def application_configuration(self) -> ApplicationConfiguration:
        return self._configuration

    @property
    def server(self) -> AsgiServer:
        return self._server

    @property
    def agent(self) -> Agent:
        return self._agent

    @property
    def token_verifier(self) -> TokenVerifier:
        return self._token_verifier

    @property
    def required_role(self) -> str | None:
        return self._server_parameters.resource_server.required_role

    @property
    def stream_agent_controller(self) -> StreamAgentController:
        return _booted(self._stream_agent_controller)

    @property
    def list_conversations(self) -> ListConversationsPort:
        return _booted(self._list_conversations)

    @property
    def get_conversation(self) -> GetConversationPort:
        return _booted(self._get_conversation)

    @property
    def delete_conversation(self) -> DeleteConversationPort:
        return _booted(self._delete_conversation)

    @property
    def get_activity(self) -> GetActivityPort:
        return self._get_activity

    @property
    def run_a2a_task(self) -> RunA2aTaskPort:
        return _booted(self._run_a2a_task)

    @property
    def a2a_task_store(self) -> VersionedTaskStore:
        return _booted(self._a2a_task_store)

    @property
    def a2a_event_stream(self) -> TaskEventStream:
        return _booted(self._a2a_event_stream)

    @property
    def a2a_agent_card(self) -> AgentCard:
        return self._a2a.card

    @property
    def a2a_request_handler(self) -> RequestHandler:
        return self._a2a.request_handler

    @cached_property
    def list_models(self) -> ListModelsPort:
        return self._list_models()

    @cached_property
    def list_agents(self) -> ListAgentsPort:
        return ListAgents(self._agent, self._tools.peer_directory)

    @cached_property
    def a2a_options(self) -> DescribeA2aOptionsPort:
        return DescribeA2aOptions(self.list_models)

    @cached_property
    def actuator(self) -> Actuator:
        return Actuator(
            name=APPLICATION_NAME,
            version=APPLICATION_VERSION,
            environment=self._settings.deployment_environment,
            authors=APPLICATION_AUTHORS,
            is_ready=lambda: self.is_ready,
        )

    @cached_property
    def _a2a_settings(self) -> A2aSettings:
        return A2aSettings.of(self._configuration.operation.a2a(A2A_OPERATION))

    @cached_property
    def _a2a(self) -> A2aDI:
        return A2aDI(
            self._agent,
            APPLICATION_VERSION,
            self._server_parameters,
            self._a2a_settings,
            self._logging,
            run_task=lambda: self.run_a2a_task,
            task_store=lambda: self.a2a_task_store,
            event_stream=lambda: self.a2a_event_stream,
        )

    @cached_property
    def _background(self) -> list[asyncio.Task[None]]:
        return []

    async def boot(self) -> None:
        _ = self._models.http_clients
        await self._start_factories()
        transcripts = await self._storage.transcripts()
        memory = await self._storage.conversation_memory()
        handle_message = await self._handle_message(transcripts)
        parameters = self._server_parameters
        self._stream_agent_controller = StreamAgentController(
            handle_message,
            OpenConversation(transcripts),
            QueueTurnEventStream,
            self._logging,
            max_concurrent_streams=parameters.max_concurrent_streams,
        )
        self._list_conversations = ListConversations(transcripts)
        self._get_conversation = GetConversation(transcripts)
        self._delete_conversation = DeleteConversation(transcripts, memory)
        self._run_a2a_task = RunA2aTask(handle_message, QueueTurnEventStream, self.list_models)
        _ = self._activity_gauges
        tasks = await self._storage.a2a_tasks()
        self._a2a_task_store = await self._a2a.task_store(tasks)
        self._a2a_event_stream = await self._a2a.event_stream(tasks)
        if not self._background:
            self._start("mcp-tool-refresher", self._tools.refresher.run())
            retention = self._a2a.retention(tasks)
            if retention is not None:
                self._start("a2a-task-retention", retention.run())
            ttl = self._storage.conversation_ttl()
            if ttl is not None:
                purge = PurgeConversations(memory, transcripts, ttl, utc_now)
                cleanup = ConversationRetention(purge, ttl, self._logging)
                self._start("conversation-retention", cleanup.run())
        self._ready = True
        self.logging.info("Agent container booted")

    async def stop(self) -> None:
        self._ready = False
        while self._background:
            task = self._background.pop()
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await self.close()
        self.logging.info("Agent container shut down")

    @property
    def is_ready(self) -> bool:
        return self._ready

    def _start(self, name: str, work: Coroutine[Any, Any, None]) -> None:
        self._background.append(asyncio.create_task(work, name=name))


def _booted[T](value: T | None) -> T:
    if value is None:
        raise RuntimeError(NOT_BOOTED)
    return value
