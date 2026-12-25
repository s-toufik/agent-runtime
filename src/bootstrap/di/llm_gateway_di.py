from functools import cached_property

from httpx import AsyncClient
from pycraftcore.application_configuration import ApplicationConfiguration
from pycraftcore.application_configuration.model import ApiConnector, ApiOperation
from pycraftcore.circuit_breaker.configuration import CircuitBreakerSettings
from pycraftcore.http.configuration import HttpClientSettings, LimitsSettings
from pycraftcore.http.policy.http_error_policy import is_business_error
from pycraftcore.logger.port import Logger
from pycraftcore.resilient_http.adapter import ResilientTransportFactory
from pycraftcore.resilient_http.configuration import ResilientHttpSettings
from pycraftcore.retry.configuration import RetrySettings
from pycraftcore.telemetry.port import TelemetryProvider

from agent_runtime.adapter.outbound.llm.answered_by_header import AnsweredByHeader
from agent_runtime.adapter.outbound.llm.langchain.chat_models import ChatModels
from agent_runtime.adapter.outbound.llm.mapper import LlmOperationMapper
from agent_runtime.adapter.outbound.llm.retry_policy import should_retry_model_call
from agent_runtime.application.port.outbound.answered_by_recorder import AnsweredByRecorder
from agent_runtime.domain.turn.turn_defaults import TurnDefaults
from bootstrap.constant import LLM_OPERATION


class LlmGatewayDI:
    def __init__(
        self,
        configuration: ApplicationConfiguration,
        logger: Logger,
        telemetry: TelemetryProvider,
        answered_by: AnsweredByRecorder,
    ) -> None:
        self._configuration = configuration
        self._logger = logger
        self._telemetry = telemetry
        self._answered_by = answered_by

    @cached_property
    def turn_defaults(self) -> TurnDefaults:
        return self._mapper.turn_defaults()

    @cached_property
    def chat_models(self) -> ChatModels:
        return ChatModels(self._mapper.connector(), self._mapper.parameters(), self.http_client)

    @cached_property
    def http_client(self) -> AsyncClient:
        client = self.transport_factory(self._operation.connector).create_async_client()
        return AnsweredByHeader(self._answered_by).listen_to(client)

    @cached_property
    def _operation(self) -> ApiOperation:
        return self._configuration.operation.api(LLM_OPERATION)

    @cached_property
    def _mapper(self) -> LlmOperationMapper:
        return LlmOperationMapper(self._operation)

    def transport_factory(self, connector: ApiConnector) -> ResilientTransportFactory:
        http_settings = HttpClientSettings(limits=LimitsSettings(timeout=connector.timeout))
        http_settings.client_params.base_url = connector.base_url
        http_settings.security.certificate = connector.certificate

        settings = ResilientHttpSettings(
            http=http_settings,
            retry=RetrySettings(
                retry_count=connector.retry,
                retry_delay=1,
                max_retry_delay=20,
                jitter=1,
                should_retry=should_retry_model_call,
            ),
            circuit_breaker=CircuitBreakerSettings(
                failure_threshold=3,
                recovery_timeout=30,
                is_excluded=is_business_error,
                name=f"llm-{connector.name}",
            ),
        )

        return ResilientTransportFactory(
            settings=settings,
            trace_manager=self._telemetry.tracer(f"llm-{connector.name}"),
            logger=self._logger,
        )

    async def close(self) -> None:
        client: AsyncClient | None = self.__dict__.pop("http_client", None)
        if client is not None:
            await client.aclose()
