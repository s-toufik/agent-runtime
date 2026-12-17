from agent_runtime.domain.request.agent_request import AgentRequest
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
