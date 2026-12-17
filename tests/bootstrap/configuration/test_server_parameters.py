from typing import Any

import pytest
from pycraftcore.application_configuration.enum import ServerType
from pycraftcore.application_configuration.model import AsgiServer

from agent_runtime.adapter.outbound.llm.enum.answer_delivery import AnswerDelivery
from bootstrap.configuration.server_parameters import ServerParameters

IDENTITY: dict[str, Any] = {
    "resource_server": {
        "issuer": "https://sso.example.com/realms/example",
        "jwks_url": "https://sso.example.com/realms/example/certs",
        "audience": "orders-api",
        "required_role": "agent:assistant",
    },
    "client": {
        "token_url": "https://sso.example.com/realms/example/token",
        "client_id": "agent-assistant",
        "client_secret": "s3cret",
    },
}


def server(**parameters: Any) -> AsgiServer:
    return AsgiServer(name="agent-runtime", type=ServerType.asgi, parameters=parameters)


def test_the_parameters_read_from_the_environment_are_typed() -> None:
    parameters = ServerParameters.of(
        server(max_concurrent_streams="12", answer_delivery="whole", **IDENTITY)
    )

    assert (parameters.max_concurrent_streams, parameters.answer_delivery) == (
        12,
        AnswerDelivery.WHOLE,
    )
    assert parameters.resource_server.required_role == "agent:assistant"
    assert parameters.client.client_id == "agent-assistant"


def test_an_unknown_answer_delivery_is_refused() -> None:
    with pytest.raises(ValueError):
        ServerParameters.of(
            server(max_concurrent_streams="12", answer_delivery="sometimes", **IDENTITY)
        )


def test_a_missing_parameter_is_named() -> None:
    with pytest.raises(KeyError, match="answer_delivery"):
        ServerParameters.of(server(max_concurrent_streams="12", **IDENTITY))
