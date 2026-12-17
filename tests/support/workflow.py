from agent_runtime.adapter.outbound.langgraph.graph.agent_graph_builder import (
    AgentGraphBuilder,
)
from agent_runtime.adapter.outbound.langgraph.graph.policy_router import PolicyRouter
from agent_runtime.adapter.outbound.langgraph.langgraph_event_publisher import (
    LangGraphEventPublisher,
)
from agent_runtime.adapter.outbound.langgraph.langgraph_workflow_runner import (
    LangGraphWorkflowRunner,
)
from agent_runtime.adapter.outbound.langgraph.node.agent_nodes import agent_nodes
from agent_runtime.adapter.outbound.langgraph.state.turn_state_codec import TurnStateCodec
from agent_runtime.application.agent.activity_tracker import ActivityTracker
from agent_runtime.application.conversation.transcript_log import TranscriptLog
from agent_runtime.application.port.outbound.model_registry import ModelRegistry
from agent_runtime.application.port.outbound.workflow_runner import WorkflowRunner
from agent_runtime.application.step.step_handler import StepHandler
from agent_runtime.application.use_case.handle_message import HandleMessage
from agent_runtime.domain.workflow.turn_policy import TurnPolicy
from tests.support.conversations import FixedClock, InMemoryTranscripts


def langgraph_runner(steps: list[StepHandler], logger, checkpointer) -> LangGraphWorkflowRunner:
    codec, policy = TurnStateCodec(), TurnPolicy()
    builder = AgentGraphBuilder(
        agent_nodes(steps, codec, LangGraphEventPublisher()), policy, PolicyRouter(policy, codec)
    )
    return LangGraphWorkflowRunner(builder.build(checkpointer), logger)


def handle_message(
    runner: WorkflowRunner,
    models: ModelRegistry,
    logger,
    transcripts: InMemoryTranscripts | None = None,
    activity: ActivityTracker | None = None,
) -> HandleMessage:
    return HandleMessage(
        runner,
        models,
        activity or ActivityTracker(),
        TranscriptLog(transcripts or InMemoryTranscripts(), FixedClock()),
        logger,
    )
