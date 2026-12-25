import os
from typing import cast

from pycraftcore.application_configuration.model import ApiConnector, ApiOperation
from pycraftcore.authentication.model.token_auth import TokenAuth
from pydantic import SecretStr

from agent_runtime.adapter.outbound.llm.enum.reasoning_effort import ReasoningEffort
from agent_runtime.adapter.outbound.llm.schema import ModelConnector, ModelParameters
from agent_runtime.domain.turn.turn_defaults import TurnDefaults
from agent_runtime.domain.turn.turn_settings import TurnSettings

NO_KEY: str = "No_Key"


class LlmOperationMapper:
    def __init__(self, operation: ApiOperation) -> None:
        self._operation = operation

    def connector(self) -> ModelConnector:
        connector: ApiConnector = self._operation.connector
        return ModelConnector(
            base_url=connector.base_url.strip(),
            api_key=SecretStr(connector_api_key(connector) or NO_KEY),
            timeout_seconds=float(connector.timeout),
            name=connector.name,
        )

    def parameters(self) -> ModelParameters:
        parameters = self._operation.parameters
        return ModelParameters(
            temperature=cast(float, parameters.get("temperature", 0.0)),
            max_output_tokens=self._output_tokens(),
            reasoning_effort=_reasoning_effort(parameters.get("reasoning_effort")),
            stream_usage=_stream_usage(),
        )

    def turn_defaults(self) -> TurnDefaults:
        parameters = self._operation.parameters
        return TurnDefaults(
            model=str(parameters.get("model") or ""),
            settings=TurnSettings(
                max_steps=cast(int, parameters.get("max_iterations", 10)),
                max_retries=cast(int, parameters.get("max_reflection_retries", 2)),
                context_tokens=cast(int, parameters.get("max_context_tokens", 8000)),
                output_tokens=self._output_tokens(),
            ),
        )

    def _output_tokens(self) -> int:
        return cast(int, self._operation.parameters.get("max_output_tokens", 8000))


def _stream_usage() -> bool:
    return os.getenv("LLM_STREAM_USAGE", "true").strip().lower() == "true"


def _reasoning_effort(value: object) -> ReasoningEffort | None:
    return ReasoningEffort(str(value)) if value else None


def connector_api_key(connector: ApiConnector) -> str | None:
    auth = connector.auth
    return auth.key_value if isinstance(auth, TokenAuth) and auth.key_value else None
