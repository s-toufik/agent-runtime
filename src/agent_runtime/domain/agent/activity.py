from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Delegation:
    peer: str
    tasks: int


@dataclass(frozen=True, slots=True)
class Activity:
    turns: int = 0
    delegations: tuple[Delegation, ...] = field(default_factory=tuple)

    @property
    def active_delegations(self) -> tuple[Delegation, ...]:
        return tuple(delegation for delegation in self.delegations if delegation.tasks > 0)
