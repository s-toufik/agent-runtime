import asyncio

import httpx
from langgraph.checkpoint.memory import InMemorySaver

from agent_runtime.adapter.inbound.web.stream.stream_agent_controller import (
    StreamAgentController,
)
from agent_runtime.adapter.outbound.agent.a2a.a2a_peer_agents import A2aPeerAgents
from agent_runtime.adapter.outbound.event.queue_turn_event_stream import QueueTurnEventStream
from agent_runtime.adapter.outbound.langgraph.langgraph_event_publisher import (
    LangGraphEventPublisher,
)
from agent_runtime.adapter.outbound.tool.toolbox import Toolbox
from agent_runtime.application.agent.delegate_tasks_tool import DelegateTasksTool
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
from agent_runtime.application.tool.tool_registry import ToolRegistry
from agent_runtime.application.use_case.handle_message import HandleMessage
from agent_runtime.domain.agent.peer_agent import PeerAgent
from agent_runtime.domain.event.progress import Progress
from agent_runtime.domain.event.turn_event import TurnEvent
from agent_runtime.domain.tool.tool_call import ToolCall
from agent_runtime.domain.turn.draft import Draft
from agent_runtime.domain.turn.intent import Intent
from agent_runtime.domain.turn.plan import PlannedStep
from agent_runtime.domain.turn.understanding import Understanding
from tests.agent_runtime.application.fakes import (
    FakeActor,
    FakeCatalog,
    FakeClassifier,
    FakeModels,
    FakePlanner,
    FakeReviewer,
    FakeSummarizer,
    FakeTokens,
)
from tests.bootstrap.application.fastapi.support import a2a_connector, fastapi_api, peer_app
from tests.support.a2a import HangingUseCase
from tests.support.conversations import open_conversations
from tests.support.identity import SIGNED_IN, signed
from tests.support.web import running_server
from tests.support.workflow import handle_message, langgraph_runner

BODY = {"message": "hi", "model_name": "m", "request_id": "r1"}
DELEGATING = {**BODY, "message": "write hello.py", "auto_approve": True}
WRITING = TurnEvent.progressed(
    Progress.tool_started(ToolCall("c1", "write_file", {"path": "hello.py"}))
)
ASK_CODING = ToolCall(
    "call_0", "delegate_tasks", {"tasks": [{"agent": "coding", "task": "write hello.py"}]}
)


class NoModels:
    async def handle(self): ...


async def test_a_client_disconnect_cancels_the_turn_and_frees_its_slot(logger) -> None:
    use_case = HangingUseCase()
    controller = StreamAgentController(
        use_case,
        open_conversations(),
        QueueTurnEventStream,
        logger,
        max_concurrent_streams=1,
        heartbeat_seconds=None,
    )
    app = fastapi_api(logger, lambda: controller, NoModels)

    async with running_server(app) as base_url:
        async with httpx.AsyncClient(base_url=base_url, headers=SIGNED_IN) as client:
            async with client.stream("POST", "/v1/api2a", json=BODY) as response:
                assert response.status_code == 200
                await use_case.started.wait()

        await asyncio.wait_for(use_case.cancelled.wait(), timeout=5)
        await asyncio.wait_for(controller._admission.acquire(), timeout=5)


def _supervisor(peers: A2aPeerAgents, logger) -> HandleMessage:
    events = LangGraphEventPublisher()
    delegate = DelegateTasksTool((PeerAgent("coding", "writes code", ()),), peers, events)
    catalog = FakeCatalog(delegate.specification)
    steps = [
        UnderstandStep(FakeClassifier(Understanding(Intent.TASK, "write hello.py")), logger),
        PlanStep(
            FakePlanner((PlannedStep("Ask coding", "delegate_tasks"),)), catalog, PeerDirectory()
        ),
        ClarifyStep(),
        ActStep(FakeActor(Draft("", (ASK_CODING,))), catalog, PeerDirectory()),
        RunToolsStep(Toolbox(ToolRegistry([delegate]), logger), events),
        ReviewStep(FakeReviewer(), logger),
        FeedbackStep(logger),
        FinishStep(),
        SummarizeStep(FakeSummarizer(), FakeTokens(0), logger),
    ]
    return handle_message(langgraph_runner(steps, logger, InMemorySaver()), FakeModels(), logger)


async def _shown(response: httpx.Response, text: str) -> None:
    async for line in response.aiter_lines():
        if text in line:
            return


async def test_a_client_disconnect_stops_the_agents_the_turn_asked(logger) -> None:
    coding = HangingUseCase(WRITING)
    async with running_server(peer_app(logger, coding)) as coding_url:
        peers = A2aPeerAgents({"coding": a2a_connector(coding_url)}, logger, signed)
        controller = StreamAgentController(
            _supervisor(peers, logger), open_conversations(), QueueTurnEventStream, logger
        )
        app = fastapi_api(logger, lambda: controller, NoModels)

        async with running_server(app) as base_url:
            async with httpx.AsyncClient(base_url=base_url, headers=SIGNED_IN) as client:
                async with client.stream("POST", "/v1/api2a", json=DELEGATING) as response:
                    await asyncio.wait_for(_shown(response, "write_file"), timeout=5)

            await asyncio.wait_for(coding.cancelled.wait(), timeout=5)
        await peers.close()
