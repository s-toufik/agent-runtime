import pytest

from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.thinking import Thinking
from agent_runtime.domain.turn.turn_defaults import TurnDefaults
from agent_runtime.domain.turn.turn_settings import TurnSettings

DEFAULTS = TurnDefaults(ModelChoice("default", Thinking.LOW), TurnSettings())


def test_a_model_choice_thinks_not_unless_asked() -> None:
    assert ModelChoice("groq/gpt-oss-20b").thinking is Thinking.NONE


@pytest.mark.parametrize("name", ["", "  "])
def test_a_model_choice_needs_a_model(name: str) -> None:
    with pytest.raises(ValueError, match="model name"):
        ModelChoice(name)


@pytest.mark.parametrize(
    ("model", "thinking", "choice"),
    [
        ("", None, ModelChoice("default", Thinking.LOW)),
        (" groq/gpt-oss-20b ", None, ModelChoice("groq/gpt-oss-20b", Thinking.LOW)),
        ("", Thinking.NONE, ModelChoice("default", Thinking.NONE)),
        (
            "google/gemini-3.6-flash",
            Thinking.HIGH,
            ModelChoice("google/gemini-3.6-flash", Thinking.HIGH),
        ),
    ],
)
def test_a_turn_takes_what_it_asks_and_the_defaults_for_the_rest(
    model: str, thinking: Thinking | None, choice: ModelChoice
) -> None:
    assert DEFAULTS.choice(model, thinking) == choice
