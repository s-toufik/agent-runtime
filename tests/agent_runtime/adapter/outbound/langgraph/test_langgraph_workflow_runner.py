from langgraph.checkpoint.memory import InMemorySaver

from agent_runtime.adapter.outbound.langgraph.langgraph_workflow_runner import (
    LangGraphWorkflowRunner,
)
from agent_runtime.adapter.outbound.llm.answered_by_recorder import ContextAnsweredByRecorder
from agent_runtime.application.agent.peer_directory import PeerDirectory
from agent_runtime.application.step.act_step import ActStep
from agent_runtime.application.step.clarify_step import ClarifyStep
from agent_runtime.application.step.feedback_step import FeedbackStep
from agent_runtime.application.step.finish_step import FinishStep
from agent_runtime.application.step.plan_step import PlanStep
from agent_runtime.application.step.review_step import ReviewStep
from agent_runtime.application.step.run_tools_step import RunToolsStep
from agent_runtime.application.step.summarize_step import SummarizeStep
from agent_runtime.application.step.understand_step import UnderstandStep
from agent_runtime.domain.conversation.conversation import Conversation
from agent_runtime.domain.event.turn_event import TurnEventKind
from agent_runtime.domain.turn.answered_by import AnsweredBy
from agent_runtime.domain.turn.draft import Draft
from agent_runtime.domain.turn.intent import Intent
from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.turn import Turn
from agent_runtime.domain.turn.understanding import Understanding
from tests.agent_runtime.application.fakes import (
    ECHO,
    EchoExecutor,
    FakeActor,
    FakeCatalog,
    FakeClassifier,
    FakePlanner,
    FakeReviewer,
    FakeSummarizer,
    FakeTokens,
)
from tests.agent_runtime.domain.builders import accept
from tests.support.workflow import langgraph_runner

RECORDER = ContextAnsweredByRecorder()


class AnsweringClassifier(FakeClassifier):
    async def understand(self, conversation: Conversation, turn: Turn) -> Understanding | None:
        RECORDER.record("nvidia/lightning")
        return await super().understand(conversation, turn)


class AnsweringActor(FakeActor):
    async def act(self, *args, **kwargs) -> Draft | None:
        RECORDER.record("groq/gpt-oss-20b")
        RECORDER.record("nvidia/lightning")
        return await super().act(*args, **kwargs)


def _runner(logger) -> LangGraphWorkflowRunner:
    catalog = FakeCatalog(ECHO)
    steps = [
        UnderstandStep(AnsweringClassifier(Understanding(Intent.DIRECT, "hi")), logger),
        PlanStep(FakePlanner(), catalog, PeerDirectory()),
        ClarifyStep(),
        ActStep(AnsweringActor(Draft("hello")), catalog, PeerDirectory()),
        RunToolsStep(EchoExecutor()),
        ReviewStep(FakeReviewer(accept()), logger),
        FeedbackStep(logger),
        FinishStep(),
        SummarizeStep(FakeSummarizer(), FakeTokens(0), logger),
    ]
    runner = langgraph_runner(steps, logger, InMemorySaver())
    return LangGraphWorkflowRunner(runner.graph, logger, answered_by=RECORDER)


async def test_the_finished_turn_names_the_models_that_answered_in_order(logger) -> None:
    events = [event async for event in _runner(logger).run("c1", Turn("hi", ModelChoice("m")))]

    finished = events[-1]
    assert finished.kind is TurnEventKind.FINISHED
    assert finished.answered_by == AnsweredBy(("nvidia/lightning", "groq/gpt-oss-20b"))
