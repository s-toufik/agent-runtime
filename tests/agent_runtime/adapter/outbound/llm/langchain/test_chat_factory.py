import pytest
from pydantic import SecretStr

from agent_runtime.adapter.outbound.llm.langchain.chat_factory import LLMChat
from agent_runtime.adapter.outbound.llm.schema import ModelConnector, ModelParameters
from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.thinking import Thinking

CONNECTOR = ModelConnector(
    base_url="http://example.com", api_key=SecretStr("key"), timeout_seconds=90
)


def test_create_chat_client_applies_every_configured_field() -> None:
    parameters = ModelParameters(temperature=0.3, max_output_tokens=1234)
    choice = ModelChoice("groq/gpt-oss-20b", Thinking.MEDIUM)

    client = LLMChat(CONNECTOR, parameters, choice).create_chat_client()

    assert client.model_name == "groq/gpt-oss-20b"
    assert client.temperature == 0.3
    assert client.max_tokens == 1234
    assert client.openai_api_base == "http://example.com"
    assert client.reasoning_effort == "medium"


@pytest.mark.parametrize("thinking", list(Thinking))
def test_the_gateway_is_told_every_thinking_level_as_reasoning_effort(thinking: Thinking) -> None:
    parameters = ModelParameters(temperature=0.0, max_output_tokens=100)

    client = LLMChat(CONNECTOR, parameters, ModelChoice("m", thinking)).create_chat_client()

    assert client.reasoning_effort == thinking.value
    assert client.extra_body is None


def test_the_langchain_openai_sdk_retries_are_disabled() -> None:
    parameters = ModelParameters(temperature=0.0, max_output_tokens=100)

    client = LLMChat(CONNECTOR, parameters, ModelChoice("m")).create_chat_client()

    assert client.client._client.max_retries == 0


def test_every_request_waits_at_most_the_connector_timeout() -> None:
    parameters = ModelParameters(temperature=0.0, max_output_tokens=100)

    client = LLMChat(CONNECTOR, parameters, ModelChoice("m")).create_chat_client()

    assert client.request_timeout == 90
    assert client.root_async_client.timeout == 90
    assert client.stream_chunk_timeout == 90
