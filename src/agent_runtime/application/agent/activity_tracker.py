from collections.abc import Generator
from contextlib import contextmanager

from agent_runtime.domain.agent.activity import Activity, Delegation


class ActivityTracker:
    def __init__(self) -> None:
        self._turns: int = 0
        self._delegations: dict[str, int] = {}

    @contextmanager
    def turn(self) -> Generator[None]:
        self._turns += 1
        try:
            yield
        finally:
            self._turns -= 1

    def started(self, agent: str) -> None:
        self._delegations[agent] = self._delegations.get(agent, 0) + 1

    def ended(self, agent: str) -> None:
        self._delegations[agent] = max(0, self._delegations.get(agent, 0) - 1)

    def snapshot(self) -> Activity:
        return Activity(
            self._turns,
            tuple(Delegation(peer, tasks) for peer, tasks in sorted(self._delegations.items())),
        )
