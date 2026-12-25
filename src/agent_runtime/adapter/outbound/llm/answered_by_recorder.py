from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

from agent_runtime.domain.turn.answered_by import AnsweredBy

_ANSWERING: ContextVar[list[str] | None] = ContextVar("answering_models", default=None)


class _TurnAnswers:
    def __init__(self, models: list[str]) -> None:
        self._models = models

    def answered_by(self) -> AnsweredBy:
        return AnsweredBy.of(self._models)


class ContextAnsweredByRecorder:
    def record(self, model: str) -> None:
        models: list[str] | None = _ANSWERING.get()
        if models is not None:
            models.append(model)

    @contextmanager
    def scope(self) -> Generator[_TurnAnswers]:
        previous: list[str] | None = _ANSWERING.get()
        models: list[str] = []
        _ANSWERING.set(models)
        try:
            yield _TurnAnswers(models)
        finally:
            _ANSWERING.set(previous)
