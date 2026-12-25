import pytest
from pydantic import ValidationError

from agent_runtime.adapter.outbound.llm.retry_policy import should_retry_model_call
from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.turn_defaults import TurnDefaults
from agent_runtime.domain.turn.turn_settings import TurnSettings
from bootstrap.di.agent_di import AgentDI
from tests.bootstrap.di.conftest import make_settings


async def test_close_is_a_no_op_when_no_client_was_built(di) -> None:
    await di._llm.close()


def test_model_calls_use_the_retry_rule_that_skips_silent_models(di) -> None:
    connector = di._llm._operation.connector

    retry = di._llm.transport_factory(connector)._settings.retry

    assert retry.should_retry is should_retry_model_call


async def test_every_model_is_called_through_the_one_gateway_client(di) -> None:
    llm = di._llm

    first = llm.chat_models.for_model(ModelChoice("nvidia/big"))
    second = llm.chat_models.for_model(ModelChoice("groq/small"))

    assert first.http_async_client is llm.http_client  # ty: ignore[unresolved-attribute]
    assert second.http_async_client is llm.http_client  # ty: ignore[unresolved-attribute]
    assert str(first.openai_api_base) == "http://llm-gateway:4000/v1"  # ty: ignore[unresolved-attribute]
    breaker = llm.transport_factory(llm._operation.connector)._settings.circuit_breaker.name
    assert breaker == "llm-llm_gateway"
    await llm.close()


def test_a_turn_without_a_model_asks_the_gateway_for_its_default(di) -> None:
    assert di._llm.turn_defaults == TurnDefaults(
        ModelChoice("default"),
        TurnSettings(max_steps=20, max_retries=2, context_tokens=16_384, output_tokens=4_096),
    )


def test_a_gateway_without_a_url_is_refused(monkeypatch) -> None:
    monkeypatch.setenv("LLM_GATEWAY_URL", "")

    with pytest.raises(ValidationError):
        _ = AgentDI(make_settings())._llm.chat_models
