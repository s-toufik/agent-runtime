from collections.abc import AsyncGenerator, Callable

from agent_runtime.application.port.inbound.handle_message_port import HandleMessagePort
from agent_runtime.application.port.outbound.turn_event_stream import TurnEventStream
from agent_runtime.application.turn.running_turn import RunningTurn
from agent_runtime.domain.a2a.a2a_task_request import A2aTaskRequest
from agent_runtime.domain.a2a.task_update import TaskUpdate
from agent_runtime.domain.request.agent_request import AgentRequest


class RunA2aTask:
    def __init__(
        self,
        handle_message: HandleMessagePort,
        stream_events: Callable[[], TurnEventStream],
    ) -> None:
        self._handle_message = handle_message
        self._stream_events = stream_events

    async def run(self, request: A2aTaskRequest) -> AsyncGenerator[TaskUpdate]:
        message = AgentRequest(
            request.text,
            request.model_name,
            request.context_id,
            request.auto_approve,
            thinking=request.thinking,
        )
        events: TurnEventStream = self._stream_events()
        turn = RunningTurn.start(self._handle_message, message, events)
        ended: bool = False
        try:
            async for event in events:
                update = TaskUpdate.after(event)
                ended = ended or update.state.ends_the_turn
                yield update
            if not ended:
                yield TaskUpdate.unanswered()
        finally:
            await turn.stop()
