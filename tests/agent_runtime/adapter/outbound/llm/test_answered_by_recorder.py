import asyncio

from agent_runtime.adapter.outbound.llm.answered_by_recorder import ContextAnsweredByRecorder
from agent_runtime.domain.turn.answered_by import AnsweredBy

RECORDER = ContextAnsweredByRecorder()


async def _turn(*models: str) -> AnsweredBy:
    with RECORDER.scope() as answers:
        for model in models:
            await asyncio.sleep(0)
            await asyncio.create_task(_answer(model))
        return answers.answered_by()


async def _answer(model: str) -> None:
    RECORDER.record(model)


async def test_a_turn_keeps_the_models_its_own_tasks_record() -> None:
    assert await _turn("groq/a", "nvidia/b", "groq/a") == AnsweredBy(("groq/a", "nvidia/b"))


async def test_turns_running_together_keep_their_own_models() -> None:
    first, second = await asyncio.gather(_turn("groq/a", "groq/a"), _turn("nvidia/b"))

    assert (first.models, second.models) == (("groq/a",), ("nvidia/b",))


def test_a_model_outside_a_turn_is_not_kept() -> None:
    RECORDER.record("groq/a")

    with RECORDER.scope() as answers:
        assert answers.answered_by().is_empty
