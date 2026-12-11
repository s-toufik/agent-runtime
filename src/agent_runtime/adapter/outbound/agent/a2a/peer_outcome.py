from pycraftcore.a2a import A2aTaskState

from agent_runtime.domain.agent.peer_reply import PeerOutcome

OUTCOMES: dict[A2aTaskState, PeerOutcome] = {
    A2aTaskState.COMPLETED: PeerOutcome.ANSWERED,
    A2aTaskState.INPUT_REQUIRED: PeerOutcome.NEEDS_INPUT,
    A2aTaskState.REJECTED: PeerOutcome.REFUSED,
    A2aTaskState.FAILED: PeerOutcome.FAILED,
    A2aTaskState.CANCELED: PeerOutcome.FAILED,
}


def peer_outcome(state: A2aTaskState) -> PeerOutcome:
    return OUTCOMES.get(state, PeerOutcome.FAILED)
