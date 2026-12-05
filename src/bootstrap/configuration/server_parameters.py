from dataclasses import dataclass

from pycraftcore.application_configuration.model import AsgiServer

from agent_runtime.adapter.outbound.llm.enum.answer_delivery import AnswerDelivery


@dataclass(frozen=True, slots=True)
class ServerParameters:
    max_concurrent_streams: int
    answer_delivery: AnswerDelivery
    storage_fallback: bool

    @classmethod
    def of(cls, server: AsgiServer) -> ServerParameters:
        return cls(
            max_concurrent_streams=int(server.parameters["max_concurrent_streams"]),
            answer_delivery=AnswerDelivery(server.parameters["answer_delivery"]),
            storage_fallback=_flag(server.parameters["storage_fallback"]),
        )


def _flag(value: object) -> bool:
    match str(value).strip().lower():
        case "true":
            return True
        case "false":
            return False
    raise ValueError(f"Expected true or false, got {value!r}")
