from collections.abc import AsyncGenerator

import pytest
from a2a.server.cluster.event_stream import TaskEventStream, VersionedEvent
from a2a.server.cluster.version import TaskVersion
from a2a.server.context import ServerCallContext
from a2a.types.a2a_pb2 import Task

from agent_runtime.adapter.inbound.a2a.delegating_task_event_stream import (
    DelegatingTaskEventStream,
)

CONTEXT = ServerCallContext()
EVENT = VersionedEvent(Task(id="t1"), TaskVersion(2))


class RecordingStream(TaskEventStream):
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict]] = []

    async def publish(self, task_id: str, event: VersionedEvent, **kwargs) -> None:
        self.calls.append(("publish", task_id, kwargs))

    async def subscribe(
        self, task_id: str, *, after: TaskVersion, **kwargs
    ) -> AsyncGenerator[VersionedEvent]:
        self.calls.append(("subscribe", task_id, kwargs))
        if TaskVersion(2).is_after(after):
            yield EVENT

    async def destroy(self, task_id: str, **kwargs) -> None:
        self.calls.append(("destroy", task_id, kwargs))


async def test_every_call_reaches_the_stream_with_the_caller_s_context() -> None:
    target = RecordingStream()
    stream = DelegatingTaskEventStream(lambda: target)

    await stream.publish("t1", EVENT, context=CONTEXT)
    events = [
        event async for event in stream.subscribe("t1", after=TaskVersion(1), context=CONTEXT)
    ]
    await stream.destroy("t1", context=CONTEXT)

    assert events == [EVENT]
    assert target.calls == [
        ("publish", "t1", {"context": CONTEXT}),
        ("subscribe", "t1", {"context": CONTEXT}),
        ("destroy", "t1", {"context": CONTEXT}),
    ]


async def test_a_call_without_context_reaches_the_stream_without_one() -> None:
    target = RecordingStream()

    await DelegatingTaskEventStream(lambda: target).destroy("t1")

    assert target.calls == [("destroy", "t1", {})]


async def test_the_stream_is_asked_for_at_each_call_not_when_built() -> None:
    streams: list[RecordingStream] = []
    stream = DelegatingTaskEventStream(lambda: streams[-1])
    streams.append(RecordingStream())

    await stream.publish("t1", EVENT)

    assert streams[0].calls == [("publish", "t1", {})]


async def test_a_stream_that_is_not_ready_says_so() -> None:
    def not_booted():
        raise RuntimeError("The agent container is not booted")

    with pytest.raises(RuntimeError, match="not booted"):
        await DelegatingTaskEventStream(not_booted).destroy("t1")
