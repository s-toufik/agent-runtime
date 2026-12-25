from agent_runtime.domain.turn.answered_by import AnsweredBy


def test_the_models_keep_the_order_they_first_answered_in() -> None:
    answered = AnsweredBy.of(["groq/gpt-oss-20b", "nvidia/lightning", "groq/gpt-oss-20b"])

    assert answered.models == ("groq/gpt-oss-20b", "nvidia/lightning")


def test_blank_names_are_not_models() -> None:
    assert AnsweredBy.of(["", "  "]).is_empty
    assert AnsweredBy().with_model(" groq/gpt-oss-20b ").models == ("groq/gpt-oss-20b",)
