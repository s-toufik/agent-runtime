from agent_runtime.application.agent.activity_tracker import ActivityTracker
from agent_runtime.domain.agent.activity import Activity


class GetActivity:
    def __init__(self, tracker: ActivityTracker) -> None:
        self._tracker = tracker

    def handle(self) -> Activity:
        return self._tracker.snapshot()
