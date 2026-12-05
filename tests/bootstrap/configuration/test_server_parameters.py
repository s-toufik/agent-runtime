import pytest
from pycraftcore.application_configuration.enum import ServerType
from pycraftcore.application_configuration.model import AsgiServer

from agent_runtime.adapter.outbound.llm.enum.answer_delivery import AnswerDelivery
from bootstrap.configuration.server_parameters import ServerParameters


def server(**parameters: str) -> AsgiServer:
    return AsgiServer(
        name="agent-runtime",
        type=ServerType.asgi,
        parameters=parameters,
    )


def test_the_parameters_read_from_the_environment_are_typed() -> None:
    parameters = ServerParameters.of(
        server(max_concurrent_streams="12", answer_delivery="whole", storage_fallback="False")
    )

    assert parameters == ServerParameters(12, AnswerDelivery.WHOLE, storage_fallback=False)


def test_a_storage_fallback_other_than_true_or_false_is_refused() -> None:
    with pytest.raises(ValueError, match="'sometimes'"):
        ServerParameters.of(
            server(
                max_concurrent_streams="12", answer_delivery="whole", storage_fallback="sometimes"
            )
        )


def test_an_unknown_answer_delivery_is_refused() -> None:
    with pytest.raises(ValueError):
        ServerParameters.of(server(max_concurrent_streams="12", answer_delivery="sometimes"))


def test_a_missing_parameter_is_named() -> None:
    with pytest.raises(KeyError, match="answer_delivery"):
        ServerParameters.of(server(max_concurrent_streams="12"))
