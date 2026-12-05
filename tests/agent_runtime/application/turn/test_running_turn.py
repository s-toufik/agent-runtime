import asyncio

from agent_runtime.adapter.outbound.event.queue_turn_event_stream import QueueTurnEventStream
from agent_runtime.application.turn.running_turn import RunningTurn
from agent_runtime.domain.request.agent_request import AgentRequest
from tests.support.a2a import ANSWERED, ScriptedUseCase, SlowToStopUseCase

REQUEST = AgentRequest(message="hi", model_name="m", request_id="r1")


async def _started(use_case: SlowToStopUseCase) -> RunningTurn:
    turn = RunningTurn.start(use_case, REQUEST, QueueTurnEventStream())
    await use_case.started.wait()
    return turn


async def _cancel_until_done(task: asyncio.Task[None]) -> None:
    while not task.done():
        task.cancel()
        await asyncio.sleep(0)


async def test_stopping_a_turn_waits_until_it_has_cleaned_up() -> None:
    use_case = SlowToStopUseCase()
    turn = await _started(use_case)

    await turn.stop()

    assert use_case.cleaned_up.is_set()


async def test_a_caller_cancelled_again_and_again_never_interrupts_the_turn_it_stops() -> None:
    use_case = SlowToStopUseCase()
    turn = await _started(use_case)
    stopping = asyncio.create_task(turn.stop())
    await asyncio.sleep(0)

    await _cancel_until_done(stopping)

    assert stopping.cancelled()
    await asyncio.wait_for(use_case.cleaned_up.wait(), timeout=1)
    assert not use_case.interrupted


async def test_a_turn_stopped_twice_is_asked_to_stop_once() -> None:
    use_case = SlowToStopUseCase()
    turn = await _started(use_case)

    await asyncio.gather(turn.stop(), turn.stop())

    assert use_case.cleaned_up.is_set()
    assert not use_case.interrupted


async def test_the_end_of_a_turn_is_told_when_it_ends_not_when_its_caller_gives_up() -> None:
    use_case = SlowToStopUseCase()
    turn = await _started(use_case)
    ended: list[bool] = []
    turn.when_ended(lambda: ended.append(True))
    stopping = asyncio.create_task(turn.stop())
    await asyncio.sleep(0)

    await _cancel_until_done(stopping)

    assert ended == []
    await asyncio.wait_for(use_case.cleaned_up.wait(), timeout=1)
    await asyncio.sleep(0)
    assert ended == [True]


async def test_stopping_a_turn_that_already_ended_changes_nothing() -> None:
    events = QueueTurnEventStream()
    turn = RunningTurn.start(ScriptedUseCase(ANSWERED), REQUEST, events)
    ended: list[bool] = []
    turn.when_ended(lambda: ended.append(True))
    [_ async for _ in events]
    await asyncio.sleep(0)

    await turn.stop()

    assert ended == [True]
