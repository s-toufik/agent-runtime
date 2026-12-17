from agent_runtime.domain.agent.activity import Activity, Delegation


def test_active_delegations_leave_out_the_peers_with_no_task_left() -> None:
    activity = Activity(2, (Delegation("kitchen", 0), Delegation("observation", 3)))

    assert activity.active_delegations == (Delegation("observation", 3),)
