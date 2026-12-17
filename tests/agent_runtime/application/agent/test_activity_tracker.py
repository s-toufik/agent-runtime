import pytest

from agent_runtime.application.agent.activity_tracker import ActivityTracker
from agent_runtime.domain.agent.activity import Activity, Delegation


def test_a_new_tracker_sees_no_activity() -> None:
    assert ActivityTracker().snapshot() == Activity()


def test_turns_count_while_they_run_even_when_they_fail() -> None:
    tracker = ActivityTracker()

    with tracker.turn():
        with pytest.raises(RuntimeError), tracker.turn():
            assert tracker.snapshot().turns == 2
            raise RuntimeError("boom")
        assert tracker.snapshot().turns == 1

    assert tracker.snapshot().turns == 0


def test_delegations_count_per_peer_and_stay_listed_once_answered() -> None:
    tracker = ActivityTracker()

    tracker.started("observation")
    tracker.started("kitchen")
    tracker.started("observation")
    tracker.ended("kitchen")
    tracker.ended("unknown")

    assert tracker.snapshot().delegations == (
        Delegation("kitchen", 0),
        Delegation("observation", 2),
        Delegation("unknown", 0),
    )
