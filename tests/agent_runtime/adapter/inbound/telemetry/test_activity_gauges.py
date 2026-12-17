from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from agent_runtime.adapter.inbound.telemetry.activity_gauges import (
    ACTIVE_DELEGATIONS,
    ACTIVE_TURNS,
    ActivityGauges,
)
from agent_runtime.adapter.outbound.telemetry.provider_meters import ProviderMeters
from agent_runtime.application.agent.activity_tracker import ActivityTracker
from agent_runtime.application.use_case.get_activity import GetActivity


def _points(reader: InMemoryMetricReader, name: str) -> dict[str, int]:
    data = reader.get_metrics_data()
    points = [
        point
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
        if metric.name == name
        for point in metric.data.data_points
    ]
    return {str(point.attributes.get("peer", "")): int(point.value) for point in points}


def _gauges(tracker: ActivityTracker) -> tuple[ActivityGauges, InMemoryMetricReader]:
    reader = InMemoryMetricReader()
    meter = MeterProvider(metric_readers=[reader]).get_meter("test")
    return ActivityGauges(GetActivity(tracker), meter), reader


def test_the_gauges_report_what_the_tracker_sees() -> None:
    tracker = ActivityTracker()
    _gauges_kept, reader = _gauges(tracker)

    with tracker.turn():
        tracker.started("observation")
        tracker.started("security")
        tracker.ended("security")
        assert _points(reader, ACTIVE_TURNS) == {"": 1}
        assert _points(reader, ACTIVE_DELEGATIONS) == {"observation": 1, "security": 0}


def test_global_meters_come_from_our_telemetry_provider() -> None:
    reader = InMemoryMetricReader()
    sdk = MeterProvider(metric_readers=[reader])

    class Provider:
        def meter(self, name: str):
            return sdk.get_meter(name)

    tracker = ActivityTracker()
    meter = ProviderMeters(Provider()).get_meter("agent-runtime.activity")
    _kept = ActivityGauges(GetActivity(tracker), meter)
    tracker.started("kitchen")

    assert _points(reader, ACTIVE_DELEGATIONS) == {"kitchen": 1}
