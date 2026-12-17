from typing import Protocol

from agent_runtime.domain.agent.activity import Activity


class GetActivityPort(Protocol):
    def handle(self) -> Activity: ...
