from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any


class RecordingDatabase:
    def __init__(self, *answers: list[dict[str, Any]]) -> None:
        self.statements: list[tuple[str, tuple[Any, ...]]] = []
        self._answers = list(answers)

    async def execute(self, query: str, parameters: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        self.statements.append((" ".join(query.split()), parameters))
        return self._answers.pop(0) if self._answers else []


class RecordingTransactionalDatabase(RecordingDatabase):
    def __init__(self, *answers: list[dict[str, Any]]) -> None:
        super().__init__(*answers)
        self.transactions: int = 0

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[RecordingDatabase]:
        self.transactions += 1
        yield self
