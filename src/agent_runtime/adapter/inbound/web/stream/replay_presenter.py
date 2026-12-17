from agent_runtime.adapter.inbound.web.stream.answer_presentation import (
    answer_content,
    answer_metadata,
)
from agent_runtime.adapter.inbound.web.stream.schema.message_stream_type import MessageStreamType
from agent_runtime.adapter.inbound.web.stream.schema.replayed_event_schema import (
    ReplayedEventSchema,
)
from agent_runtime.domain.event.turn_event import TurnEvent, TurnEventKind


class ReplayPresenter:
    def present(self, events: tuple[TurnEvent, ...]) -> list[ReplayedEventSchema]:
        return [replayed for event in events if (replayed := self._replayed(event)) is not None]

    @staticmethod
    def _replayed(event: TurnEvent) -> ReplayedEventSchema | None:
        match event.kind:
            case TurnEventKind.PROGRESS if event.progress is not None:
                return ReplayedEventSchema(
                    type=MessageStreamType.PROGRESS, content=event.progress.to_json()
                )
            case TurnEventKind.FINISHED:
                return ReplayedEventSchema(
                    type=MessageStreamType.FINAL,
                    content=answer_content(event),
                    metadata=answer_metadata(event),
                )
            case TurnEventKind.FAILED:
                return ReplayedEventSchema(type=MessageStreamType.ERROR, content=event.error)
            case _:
                return None
