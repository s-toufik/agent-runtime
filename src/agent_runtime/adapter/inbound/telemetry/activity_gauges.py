from collections.abc import Iterable

from opentelemetry import metrics

from agent_runtime.application.port.inbound.get_activity_port import GetActivityPort

ACTIVE_DELEGATIONS: str = "agent.delegations.active"
ACTIVE_TURNS: str = "agent.turns.active"


class ActivityGauges:
    def __init__(self, activity: GetActivityPort, meter: metrics.Meter | None = None) -> None:
        self._activity = activity
        source = meter or metrics.get_meter("agent-runtime.activity")
        source.create_observable_gauge(
            ACTIVE_TURNS,
            callbacks=[self._turns],
            unit="{turn}",
            description="Turns the agent is running",
        )
        source.create_observable_gauge(
            ACTIVE_DELEGATIONS,
            callbacks=[self._delegations],
            unit="{task}",
            description="Tasks handed to another agent and not answered yet",
        )

    def _turns(self, _: metrics.CallbackOptions) -> Iterable[metrics.Observation]:
        return [metrics.Observation(self._activity.handle().turns)]

    def _delegations(self, _: metrics.CallbackOptions) -> Iterable[metrics.Observation]:
        return [
            metrics.Observation(delegation.tasks, {"peer": delegation.peer})
            for delegation in self._activity.handle().delegations
        ]
