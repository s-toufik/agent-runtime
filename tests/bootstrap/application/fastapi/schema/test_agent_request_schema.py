import pytest
from pydantic import ValidationError

from agent_runtime.domain.request.agent_request import AgentRequest
from agent_runtime.domain.turn.thinking import Thinking
from bootstrap.application.fastapi.schema.agent_request_schema import (
    AgentRequestSchema,
)


def test_to_domain_maps_every_field_and_the_token_s_owner() -> None:
    schema = AgentRequestSchema(message="hi", model_name="qwen3-14b", request_id="r1")

    request = schema.to_domain("a1b2")

    assert request == AgentRequest(
        message="hi", model_name="qwen3-14b", request_id="r1", owner="a1b2"
    )


def test_auto_approve_is_off_unless_the_request_asks_for_it() -> None:
    default = AgentRequestSchema(message="hi", model_name="m", request_id="r1")
    asked = AgentRequestSchema(message="hi", model_name="m", request_id="r1", auto_approve=True)

    assert default.to_domain("a1b2").auto_approve is False
    assert asked.to_domain("a1b2").auto_approve is True


def test_the_thinking_is_the_agent_s_default_unless_the_request_asks_for_one() -> None:
    default = AgentRequestSchema(message="hi", request_id="r1")
    asked = AgentRequestSchema(message="hi", request_id="r1", thinking="medium")

    assert default.to_domain("a1b2").thinking is None
    assert asked.to_domain("a1b2").thinking is Thinking.MEDIUM


def test_an_unknown_thinking_level_is_refused() -> None:
    with pytest.raises(ValidationError):
        AgentRequestSchema(message="hi", request_id="r1", thinking="max")
