import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
import pytest
import uvicorn
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from pycraftcore.application_configuration.model import A2aConnector

from agent_runtime.adapter.outbound.agent.a2a.a2a_peer_agents import A2aPeerAgents, peer_context
from agent_runtime.adapter.outbound.llm.answered_by_recorder import ContextAnsweredByRecorder
from agent_runtime.domain.agent.peer_reply import PeerOutcome, PeerRequest
from agent_runtime.domain.event.progress import Progress
from agent_runtime.domain.event.turn_event import TurnEvent
from agent_runtime.domain.tool.tool_call import ToolCall
from agent_runtime.domain.turn.answered_by import AnsweredBy
from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.thinking import Thinking
from tests.bootstrap.application.fastapi.support import (
    a2a_connector,
    a2a_executor,
    a2a_handler,
    fastapi_api,
    peer_app,
)
from tests.support.a2a import ANSWERED, PLANNED, HangingUseCase, ScriptedUseCase, finished
from tests.support.identity import SIGNED_IN, signed

CONVERSATION = "0f6c2a8e-3b1d-4c55-9a77-2e4b8d1f6a90"
A2A_ID_SIZE = 36
WRITING = TurnEvent.progressed(
    Progress.tool_started(ToolCall("c1", "write_file", {"path": "hello.py"}))
)
HELLO = PeerRequest("coding", "hello world", CONVERSATION, ModelChoice("m"))


def _peers(logger, app, recorder: ContextAnsweredByRecorder | None = None) -> A2aPeerAgents:
    def client(connector: A2aConnector) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url=connector.base_url,
            headers=SIGNED_IN,
        )

    return A2aPeerAgents(
        {"chat": a2a_connector()}, logger, http_client=client, answered_by=recorder
    )


async def test_a_peer_is_described_from_its_card(logger) -> None:
    peers = _peers(logger, peer_app(logger, ScriptedUseCase()))

    peer = await peers.describe("chat")

    assert peer.name == "chat"
    assert peer.description == "the homelab test assistant"
    assert [skill.id for skill in peer.skills] == ["answer"]
    await peers.close()


async def test_a_peer_answers_auto_approved_with_the_model_and_thinking_in_its_own_part(
    logger,
) -> None:
    handle_message = ScriptedUseCase(ANSWERED)
    peers = _peers(logger, peer_app(logger, handle_message))

    reply = await peers.ask(
        PeerRequest("chat", "meaning?", CONVERSATION, ModelChoice("m", Thinking.HIGH))
    )

    assert (reply.outcome, reply.text) == (PeerOutcome.ANSWERED, "42")
    [request] = handle_message.requests
    assert request.message == "meaning?"
    assert request.auto_approve is True
    assert request.model_name == "m"
    assert request.thinking is Thinking.HIGH
    assert request.request_id == peer_context(CONVERSATION, "chat")
    await peers.close()


async def test_the_models_that_answered_for_a_peer_join_the_asking_turn(logger) -> None:
    answered = replace(finished("42"), answered_by=AnsweredBy(("nvidia/lightning", "groq/qwen")))
    recorder = ContextAnsweredByRecorder()
    peers = _peers(logger, peer_app(logger, ScriptedUseCase([answered])), recorder)

    with recorder.scope() as answers:
        reply = await peers.ask(PeerRequest("chat", "meaning?", CONVERSATION, ModelChoice("m")))

    assert reply.text == "42"
    assert answers.answered_by() == AnsweredBy(("nvidia/lightning", "groq/qwen"))
    await peers.close()


def test_each_peer_has_its_own_part_of_the_conversation_within_the_a2a_id_size() -> None:
    chat, observation = (
        peer_context(CONVERSATION, "chat"),
        peer_context(CONVERSATION, "observation"),
    )

    assert chat == peer_context(CONVERSATION, "chat")
    assert chat != observation
    assert len(chat) == len(observation) == A2A_ID_SIZE


async def test_a_peer_that_waits_for_input_says_what_it_waits_for(logger) -> None:
    peers = _peers(logger, peer_app(logger, ScriptedUseCase(PLANNED)))

    reply = await peers.ask(PeerRequest("chat", "do it", CONVERSATION, ModelChoice("m")))

    assert reply.outcome is PeerOutcome.NEEDS_INPUT
    assert "### Plan" in reply.text
    await peers.close()


async def test_a_peer_that_cannot_be_reached_is_reported_not_raised(logger) -> None:
    def refused(connector: A2aConnector) -> httpx.AsyncClient:
        def fail(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=request)

        return httpx.AsyncClient(transport=httpx.MockTransport(fail))

    peers = A2aPeerAgents({"chat": a2a_connector()}, logger, http_client=refused)

    reply = await peers.ask(PeerRequest("chat", "hello", CONVERSATION, ModelChoice("m")))

    assert reply.outcome is PeerOutcome.UNREACHABLE
    assert logger.messages("warning")
    await peers.close()


def test_an_agent_without_a_url_is_not_offered(logger) -> None:
    peers = A2aPeerAgents(
        {"chat": a2a_connector(""), "travel": a2a_connector("http://travel")}, logger
    )

    assert peers.names == ("travel",)


async def test_what_a_peer_does_arrives_while_it_works_and_its_answer_at_the_end(logger) -> None:
    from agent_runtime.domain.tool.tool_result import ToolResult
    from agent_runtime.domain.turn.plan import Plan, PlannedStep
    from agent_runtime.domain.turn.plan_progress import PlanProgress
    from tests.support.a2a import finished

    plan = Plan("logs", (PlannedStep("Read caddy's logs", "loki_query"),))
    working = [
        Progress.plan(PlanProgress(plan, done=0)),
        Progress.tool_started(ToolCall("c1", "loki_query", {"query": '{app="caddy"}'})),
        Progress.tool_finished(ToolResult("c1", "loki_query", "3 lines")),
        Progress.plan(PlanProgress(plan, done=1)),
    ]
    script = [TurnEvent.progressed(progress) for progress in working] + [finished("caddy is fine")]
    peers = _peers(logger, peer_app(logger, ScriptedUseCase(script)))
    heard: list[Progress] = []

    async def listen(progress: Progress) -> None:
        heard.append(progress)

    reply = await peers.ask(
        PeerRequest("chat", "caddy logs?", CONVERSATION, ModelChoice("m")), listen
    )

    assert heard == working
    assert (reply.outcome, reply.text) == (PeerOutcome.ANSWERED, "caddy is fine")
    await peers.close()


@asynccontextmanager
async def _served(app) -> AsyncIterator[str]:
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port: int = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await serving


async def _heard_working(peers: A2aPeerAgents) -> asyncio.Task:
    heard = asyncio.Event()

    async def listen(progress: Progress) -> None:
        heard.set()

    asking = asyncio.create_task(peers.ask(HELLO, listen))
    await asyncio.wait_for(heard.wait(), 5)
    return asking


async def test_a_peer_stops_its_task_when_the_one_asking_stops_waiting(logger) -> None:
    peer = HangingUseCase(WRITING)
    async with _served(peer_app(logger, peer)) as url:
        peers = A2aPeerAgents({"coding": a2a_connector(url)}, logger, signed)
        asking = await _heard_working(peers)

        asking.cancel()

        with pytest.raises(asyncio.CancelledError):
            await asking
        assert peer.cancelled.is_set()
        await peers.close()


async def test_a_peer_stops_its_task_even_when_the_one_asking_is_cancelled_again_and_again(
    logger,
) -> None:
    peer = HangingUseCase(WRITING)
    async with _served(peer_app(logger, peer)) as url:
        peers = A2aPeerAgents({"coding": a2a_connector(url)}, logger, signed)
        asking = await _heard_working(peers)

        while not asking.done():
            asking.cancel()
            await asyncio.sleep(0)

        await asyncio.wait_for(peer.cancelled.wait(), 5)
        await peers.close()
    assert any("cancelled task" in message for message in logger.messages("info"))


class _SlowToAnswer(AgentExecutor):
    def __init__(self, executor: AgentExecutor) -> None:
        self._executor = executor
        self.reached = asyncio.Event()

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        self.reached.set()
        await asyncio.sleep(0.2)
        await self._executor.execute(context, event_queue)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        await self._executor.cancel(context, event_queue)


async def test_a_peer_left_before_it_names_its_task_still_stops_that_task(logger) -> None:
    peer = HangingUseCase(WRITING)
    slow = _SlowToAnswer(a2a_executor(logger, peer))
    async with _served(fastapi_api(logger, lambda: None, a2a=a2a_handler(slow))) as url:
        peers = A2aPeerAgents({"coding": a2a_connector(url)}, logger, signed)
        asking = asyncio.create_task(peers.ask(HELLO))
        await asyncio.wait_for(slow.reached.wait(), 5)

        asking.cancel()

        with pytest.raises(asyncio.CancelledError):
            await asking
        await asyncio.wait_for(peer.cancelled.wait(), 5)
        await peers.close()
