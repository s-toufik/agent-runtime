import asyncio
from collections.abc import Callable
from typing import Self

from agent_runtime.application.port.inbound.handle_message_port import HandleMessagePort
from agent_runtime.application.port.outbound.turn_event_stream import TurnEventStream
from agent_runtime.domain.request.agent_request import AgentRequest


class RunningTurn:
    def __init__(self, task: asyncio.Task[None]) -> None:
        self._task = task

    @classmethod
    def start(
        cls, handle_message: HandleMessagePort, request: AgentRequest, events: TurnEventStream
    ) -> Self:
        return cls(asyncio.create_task(handle_message.handle(request, events)))

    def when_ended(self, callback: Callable[[], object]) -> None:
        self._task.add_done_callback(lambda _: callback())

    async def stop(self) -> None:
        if not self._task.cancelling():
            self._task.cancel()
        await asyncio.wait({self._task})
