import pytest
from pycraftcore.application_configuration.enum import ConnectorType, OperationType
from pycraftcore.application_configuration.model import ApiConnector, ApiOperation
from pycraftcore.authentication import NoAuth
from pycraftcore.authentication.model.auth_type import AuthType
from pycraftcore.authentication.model.token_auth import TokenAuth
from pycraftcore.http.enum import HttpMethod
from pydantic import SecretStr, ValidationError

from agent_runtime.adapter.outbound.llm.mapper import LlmOperationMapper
from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.thinking import Thinking
from agent_runtime.domain.turn.turn_defaults import TurnDefaults
from agent_runtime.domain.turn.turn_settings import TurnSettings


def make_operation(parameters: dict, auth: NoAuth | TokenAuth | None = None) -> ApiOperation:
    connector = ApiConnector(
        name="conn",
        type=ConnectorType.api,
        auth=auth or NoAuth(type=AuthType.none),
        base_url="http://example.com",
        timeout=10,
        retry=1,
    )
    return ApiOperation(
        name="llm",
        type=OperationType.api,
        connector=connector,
        endpoint="/chat",
        method=HttpMethod.POST,
        parameters=parameters,
    )


def test_maps_the_connector_base_url_and_a_placeholder_api_key() -> None:
    connector = LlmOperationMapper(make_operation({})).connector()

    assert connector.base_url == "http://example.com"
    assert isinstance(connector.api_key, SecretStr)
    assert connector.api_key.get_secret_value() == "No_Key"


def test_the_connector_timeout_bounds_every_model_request() -> None:
    connector = LlmOperationMapper(make_operation({})).connector()

    assert connector.timeout_seconds == 10


def test_a_token_connector_passes_its_key_to_the_model_client() -> None:
    auth = TokenAuth(type=AuthType.token, key_name="apikey", key_value="sk-test")
    connector = LlmOperationMapper(make_operation({}, auth)).connector()

    assert connector.api_key.get_secret_value() == "sk-test"


def test_defaults_every_parameter_when_absent() -> None:
    parameters = LlmOperationMapper(make_operation({})).parameters()

    assert parameters.max_output_tokens == 8000
    assert parameters.temperature == 0.0


def test_uses_explicit_parameters_when_present() -> None:
    parameters = LlmOperationMapper(
        make_operation({"max_output_tokens": 500, "temperature": 0.7})
    ).parameters()

    assert parameters.max_output_tokens == 500
    assert parameters.temperature == 0.7


@pytest.mark.parametrize(
    ("configured", "thinking"),
    [(None, Thinking.NONE), ("none", Thinking.NONE), ("high", Thinking.HIGH)],
)
def test_the_reasoning_effort_is_the_default_thinking(
    configured: str | None, thinking: Thinking
) -> None:
    operation = make_operation({"model": "default", "reasoning_effort": configured})

    assert LlmOperationMapper(operation).turn_defaults().model.thinking is thinking


def test_an_unknown_reasoning_effort_is_refused() -> None:
    with pytest.raises(ValueError):
        LlmOperationMapper(
            make_operation({"model": "m", "reasoning_effort": "max"})
        ).turn_defaults()


def test_the_turn_defaults_are_the_default_model_and_the_turn_budget() -> None:
    defaults = LlmOperationMapper(
        make_operation(
            {
                "model": "default",
                "max_output_tokens": 500,
                "max_context_tokens": 2_000,
                "max_iterations": 3,
                "max_reflection_retries": 1,
            }
        )
    ).turn_defaults()

    assert defaults == TurnDefaults(
        ModelChoice("default"),
        TurnSettings(max_steps=3, max_retries=1, context_tokens=2_000, output_tokens=500),
    )


def test_an_operation_without_a_default_model_is_refused() -> None:
    with pytest.raises(ValueError, match="model name"):
        LlmOperationMapper(make_operation({})).turn_defaults()


def test_a_connector_without_a_url_is_refused() -> None:
    operation = make_operation({})
    operation.connector.base_url = "  "

    with pytest.raises(ValidationError):
        LlmOperationMapper(operation).connector()
