from collections.abc import AsyncGenerator, Callable

from a2a.server.cluster import TaskEventStream, TaskVersion, VersionedEvent
from a2a.server.context import ServerCallContext


class DelegatingTaskEventStream(TaskEventStream):
    def __init__(self, stream: Callable[[], TaskEventStream]) -> None:
        self._stream = stream

    async def publish(
        self, task_id: str, event: VersionedEvent, context: ServerCallContext | None = None
    ) -> None:
        await self._stream().publish(task_id, event, **_with(context))

    async def subscribe(
        self, task_id: str, *, after: TaskVersion, context: ServerCallContext | None = None
    ) -> AsyncGenerator[VersionedEvent]:
        async for event in self._stream().subscribe(task_id, after=after, **_with(context)):
            yield event

    async def destroy(self, task_id: str, context: ServerCallContext | None = None) -> None:
        await self._stream().destroy(task_id, **_with(context))


def _with(context: ServerCallContext | None) -> dict[str, ServerCallContext]:
    return {} if context is None else {"context": context}
