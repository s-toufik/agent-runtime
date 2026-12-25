import httpx
import pytest
from langchain_core.exceptions import ModelError
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import SecretStr

from agent_runtime.adapter.outbound.llm.langchain.chat_factory import LLMChat
from agent_runtime.adapter.outbound.llm.langchain.chat_models import MAX_CLIENTS, ChatModels
from agent_runtime.adapter.outbound.llm.langchain.context_window import ContextWindow
from agent_runtime.adapter.outbound.llm.langchain.model_call import invoke
from agent_runtime.adapter.outbound.llm.langchain.token_counter import (
    EstimatedTokenCounter,
    count_tokens,
)
from agent_runtime.adapter.outbound.llm.schema import ModelConnector, ModelParameters
from agent_runtime.domain.conversation.conversation import Conversation
from agent_runtime.domain.conversation.message import Message, Speaker
from agent_runtime.domain.exception.agent_unavailable_exception import (
    AgentUnavailableException,
)
from agent_runtime.domain.exception.model_rejected_exception import ModelRejectedException
from agent_runtime.domain.turn.model_choice import ModelChoice
from tests.agent_runtime.adapter.outbound.llm.langchain.fakes import FakeLLM

CONNECTOR = ModelConnector(
    base_url="http://llm-gateway:4000/v1", api_key=SecretStr("k"), timeout_seconds=60
)
PARAMETERS = ModelParameters(temperature=0.0, max_output_tokens=100)


def test_chat_clients_are_built_once_per_model() -> None:
    models = ChatModels(CONNECTOR, PARAMETERS)

    big = models.for_model(ModelChoice("nvidia/big"))

    assert models.for_model(ModelChoice("nvidia/big")) is big
    assert big.model_name == "nvidia/big"  # ty: ignore[unresolved-attribute]
    assert models.for_model(ModelChoice("groq/small")).model_name == "groq/small"  # ty: ignore[unresolved-attribute]


def test_the_oldest_chat_client_is_dropped_once_there_are_too_many() -> None:
    models = ChatModels(CONNECTOR, PARAMETERS)
    first = models.for_model(ModelChoice("model-0"))

    for index in range(1, MAX_CLIENTS + 1):
        models.for_model(ModelChoice(f"model-{index}"))

    assert models.for_model(ModelChoice("model-0")) is not first


async def test_every_model_is_called_through_the_gateway_s_client() -> None:
    client = httpx.AsyncClient()
    models = ChatModels(CONNECTOR, PARAMETERS, client)

    for name in ("nvidia/big", "google/small"):
        model = models.for_model(ModelChoice(name))
        assert model.http_async_client is client  # ty: ignore[missing-attribute]
        assert str(model.openai_api_base) == "http://llm-gateway:4000/v1"  # ty: ignore[missing-attribute]
    await client.aclose()


class _Unavailable(ModelError):
    is_retryable = True


async def test_a_retryable_model_error_means_the_agent_is_unavailable() -> None:
    with pytest.raises(AgentUnavailableException):
        await invoke(FakeLLM(replies=[_Unavailable("503")]), [])  # ty: ignore[invalid-argument-type]


async def test_a_non_retryable_model_error_means_the_model_server_rejected_the_request() -> None:
    with pytest.raises(ModelRejectedException, match="404 page not found"):
        await invoke(FakeLLM(replies=[ModelError("404 page not found")]), [])  # ty: ignore[invalid-argument-type]


async def test_a_model_server_that_never_answers_makes_the_agent_unavailable() -> None:
    def silent(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("no answer", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(silent)) as client:
        model = LLMChat(CONNECTOR, PARAMETERS, ModelChoice("m"), client).create_chat_client()

        with pytest.raises(AgentUnavailableException):
            await invoke(model, [HumanMessage(content="hi")])


def _history(count: int) -> Conversation:
    return Conversation(
        "c1",
        messages=[
            Message(Speaker.USER if i % 2 == 0 else Speaker.ASSISTANT, f"message number {i}")
            for i in range(count)
        ],
        summary="earlier talk",
    )


def test_the_window_adds_the_summary_and_keeps_the_tail() -> None:
    tail = [HumanMessage(content="now")]

    built = ContextWindow().build("system", _history(2), 10_000, tail)

    assert built[0] == SystemMessage(
        content="system\n\nSummary of the earlier conversation:\nearlier talk"
    )
    assert [m.content for m in built[1:]] == ["message number 0", "message number 1", "now"]


def test_the_window_keeps_only_the_most_recent_history_that_fits() -> None:
    history = ContextWindow.history(_history(10), budget=20)

    assert history
    assert history[-1].content == "message number 9"
    assert history[0].type == "human"
    assert len(history) < 10


def test_tokens_are_estimated_from_words_and_punctuation() -> None:
    assert count_tokens("") == 0
    assert count_tokens("hello world") == 2
    assert count_tokens("file.md") == 2
    assert EstimatedTokenCounter().count([Message(Speaker.USER, "hello world")]) == 6
