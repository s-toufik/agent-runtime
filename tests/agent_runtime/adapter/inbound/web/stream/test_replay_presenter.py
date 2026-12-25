from agent_runtime.adapter.inbound.web.stream.answer_presentation import APPROVAL_PROMPT
from agent_runtime.adapter.inbound.web.stream.replay_presenter import ReplayPresenter
from agent_runtime.adapter.inbound.web.stream.schema.message_stream_type import MessageStreamType
from agent_runtime.domain.event.progress import Progress, ProgressKind
from agent_runtime.domain.event.turn_event import TurnEvent, TurnEventKind
from agent_runtime.domain.turn.answer import Answer
from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.outcome import Outcome
from agent_runtime.domain.turn.turn import Turn
from agent_runtime.domain.workflow.step import Step


def test_kept_events_replay_as_the_frames_the_stream_sent() -> None:
    progress = Progress(ProgressKind.AGENT, name="kitchen", state="working")
    finished = TurnEvent(
        TurnEventKind.FINISHED,
        answer=Answer("### Plan", Outcome.AWAITING_APPROVAL),
        steps_taken=2,
        max_steps=8,
        model="m",
    )

    frames = ReplayPresenter().present(
        (
            TurnEvent.progressed(progress),
            TurnEvent.entering(Step.PLAN, Turn(request="hi", model=ModelChoice("m"))),
            finished,
            TurnEvent.failed("boom"),
        )
    )

    assert [frame.model_dump(mode="json") for frame in frames] == [
        {"type": "progress", "content": progress.to_json(), "metadata": {}},
        {
            "type": "final",
            "content": f"### Plan\n\n---\n{APPROVAL_PROMPT}",
            "metadata": {
                "model": "m",
                "outcome": "awaiting_approval",
                "iteration": "2",
                "max_iteration": "8",
            },
        },
        {"type": "error", "content": "boom", "metadata": {}},
    ]
    assert frames[1].type is MessageStreamType.FINAL
