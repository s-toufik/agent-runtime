from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AnsweredBy:
    models: tuple[str, ...] = ()

    @classmethod
    def of(cls, models: Iterable[str]) -> AnsweredBy:
        answered = cls()
        for model in models:
            answered = answered.with_model(model)
        return answered

    @property
    def is_empty(self) -> bool:
        return not self.models

    def with_model(self, model: str) -> AnsweredBy:
        name = model.strip()
        if not name or name in self.models:
            return self
        return AnsweredBy((*self.models, name))
