from agent_runtime.adapter.inbound.turn_status import step_status
from agent_runtime.adapter.inbound.web.stream.answer_presentation import (
    answer_content,
    answer_metadata,
)
from agent_runtime.adapter.inbound.web.stream.schema.agent_message_schema import AgentMessageSchema
from agent_runtime.adapter.inbound.web.stream.schema.agent_message_stream_schema import (
    AgentMessageStreamSchema,
)
from agent_runtime.adapter.inbound.web.stream.schema.message_stream_type import MessageStreamType
from agent_runtime.domain.event.turn_event import TurnEvent, TurnEventKind


class SsePresenter:
    def present(self, event: TurnEvent, session_id: str) -> list[bytes]:
        match event.kind:
            case TurnEventKind.STEP_STARTED:
                status = step_status(event)
                return [_stream(MessageStreamType.STATUS, status)] if status else []
            case TurnEventKind.ANSWER_DELTA:
                return [_stream(MessageStreamType.TOKEN, event.text)]
            case TurnEventKind.PROGRESS:
                progress = event.progress
                return [_stream(MessageStreamType.PROGRESS, progress.to_json())] if progress else []
            case TurnEventKind.FINISHED:
                final = AgentMessageSchema(
                    session_id=session_id,
                    content=answer_content(event),
                    metadata=answer_metadata(event),
                )
                return [final.serialize()]
            case TurnEventKind.FAILED:
                return [_stream(MessageStreamType.ERROR, event.error)]

    @staticmethod
    def complete() -> bytes:
        return _stream(MessageStreamType.COMPLETE, "")

    @staticmethod
    def error(trace: str) -> bytes:
        return _stream(MessageStreamType.ERROR, trace)


def _stream(event_type: MessageStreamType, content: str) -> bytes:
    return AgentMessageStreamSchema(type=event_type, content=content).serialize()
