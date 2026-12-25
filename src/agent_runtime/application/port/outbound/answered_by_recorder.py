from contextlib import AbstractContextManager
from typing import Protocol

from agent_runtime.domain.turn.answered_by import AnsweredBy


class AnsweredByScope(Protocol):
    def answered_by(self) -> AnsweredBy: ...


class AnsweredByRecorder(Protocol):
    def record(self, model: str) -> None: ...

    def scope(self) -> AbstractContextManager[AnsweredByScope]: ...
