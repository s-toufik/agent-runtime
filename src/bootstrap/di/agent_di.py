from functools import cached_property

import httpx
from pycraftcore.oidc import ClientCredentialsTokenProvider, JwksTokenVerifier

from agent_runtime.adapter.inbound.telemetry.activity_gauges import ActivityGauges
from agent_runtime.adapter.outbound.llm.answered_by_recorder import ContextAnsweredByRecorder
from agent_runtime.adapter.outbound.llm.langchain.prompts.generic_prompts import prompt_book
from agent_runtime.adapter.outbound.llm.langchain.prompts.prompt_book import PromptBook
from agent_runtime.application.agent.activity_tracker import ActivityTracker
from agent_runtime.application.conversation.transcript_log import TranscriptLog
from agent_runtime.application.port.inbound.get_activity_port import GetActivityPort
from agent_runtime.application.port.outbound.transcript_repository import TranscriptRepository
from agent_runtime.application.use_case.get_activity import GetActivity
from agent_runtime.application.use_case.handle_message import HandleMessage
from agent_runtime.domain.agent.agent import Agent
from bootstrap.configuration.agent_definition import LoadAgentDefinition
from bootstrap.configuration.server_parameters import ServerParameters
from bootstrap.constant import IDENTITY_TIMEOUT
from bootstrap.di.base_di import BaseDI
from bootstrap.di.clock import utc_now
from bootstrap.di.llm_gateway_di import LlmGatewayDI
from bootstrap.di.storage_di import StorageDI
from bootstrap.di.tools_di import ToolsDI
from bootstrap.di.workflow_di import WorkflowDI


class AgentDI(BaseDI):
    @cached_property
    def _agent(self) -> Agent:
        return LoadAgentDefinition(self._settings.agents_directory, self._settings.agent)()

    @cached_property
    def _prompts(self) -> PromptBook:
        return prompt_book(self._agent.description, self._agent.prompts)

    @cached_property
    def _server_parameters(self) -> ServerParameters:
        return ServerParameters.of(self._server)

    @cached_property
    def _tools(self) -> ToolsDI:
        return ToolsDI(
            self._configuration,
            self._logging,
            self._access_tokens,
            self._activity,
            self._agent.tool_scope,
            self._agent.peers,
            self._answered_by,
        )

    @cached_property
    def _answered_by(self) -> ContextAnsweredByRecorder:
        return ContextAnsweredByRecorder()

    @cached_property
    def _activity(self) -> ActivityTracker:
        return ActivityTracker()

    @cached_property
    def _get_activity(self) -> GetActivityPort:
        return GetActivity(self._activity)

    @cached_property
    def _activity_gauges(self) -> ActivityGauges:
        return ActivityGauges(self._get_activity)

    @cached_property
    def _identity_http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=IDENTITY_TIMEOUT)

    @cached_property
    def _token_verifier(self) -> JwksTokenVerifier:
        return JwksTokenVerifier.of(self._server_parameters.resource_server, self._identity_http)

    @cached_property
    def _access_tokens(self) -> ClientCredentialsTokenProvider:
        return ClientCredentialsTokenProvider.of(
            self._server_parameters.client, self._identity_http
        )

    @cached_property
    def _llm(self) -> LlmGatewayDI:
        return LlmGatewayDI(
            self._configuration, self._logging, self._telemetry_provider, self._answered_by
        )

    @cached_property
    def _storage(self) -> StorageDI:
        return StorageDI(
            self._configuration,
            self._logging,
            self._register_repository,
            self._agent.name,
        )

    @cached_property
    def _workflow(self) -> WorkflowDI:
        return WorkflowDI(
            self._llm.chat_models,
            self._logging,
            answer_delivery=self._server_parameters.answer_delivery,
            prompts=self._prompts,
            shape=self._agent.turns,
            peers=self._tools.peer_directory,
            answered_by=self._answered_by,
        )

    async def _handle_message(self, transcripts: TranscriptRepository) -> HandleMessage:
        runner = self._workflow.runner(
            await self._tools.toolbox(), await self._storage.checkpointer()
        )
        return HandleMessage(
            runner,
            self._llm.turn_defaults,
            self._activity,
            TranscriptLog(transcripts, utc_now),
            self._logging,
        )

    async def close(self) -> None:
        storage: StorageDI | None = self.__dict__.get("_storage")
        if storage is not None:
            await storage.close()
        await self._stop_factories()
        for module in (self.__dict__.get("_llm"), self.__dict__.get("_tools")):
            if module is not None:
                await module.close()
        identity: httpx.AsyncClient | None = self.__dict__.get("_identity_http")
        if identity is not None:
            await identity.aclose()
        await self._shutdown_telemetry()
