from typing import Protocol


class DelegationMeter(Protocol):
    def started(self, agent: str) -> None: ...

    def ended(self, agent: str) -> None: ...
