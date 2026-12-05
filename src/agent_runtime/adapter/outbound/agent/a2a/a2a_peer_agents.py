import asyncio
import uuid
from collections.abc import Callable, Mapping

import httpx
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import new_text_message
from a2a.types.a2a_pb2 import AgentCard, Message, Role
from pycraftcore.application_configuration.model import A2aConnector
from pycraftcore.logger.port import Logger

from agent_runtime.adapter.outbound.agent.a2a.peer_task import OUTCOMES, PeerRun, PeerTask
from agent_runtime.application.port.outbound.peer_agents import ProgressListener
from agent_runtime.domain.a2a.turn_options import AUTO_APPROVE_KEY, MODEL_KEY
from agent_runtime.domain.agent.agent_skill import AgentSkill
from agent_runtime.domain.agent.peer_agent import PeerAgent
from agent_runtime.domain.agent.peer_reply import PeerOutcome, PeerReply, PeerRequest

PEER_CONTEXTS: uuid.UUID = uuid.uuid5(uuid.NAMESPACE_URL, "urn:agent-runtime:peer-context")


class A2aPeerAgents:
    def __init__(
        self,
        connectors: Mapping[str, A2aConnector],
        logger: Logger,
        http_client: Callable[[A2aConnector], httpx.AsyncClient] | None = None,
    ) -> None:
        self._connectors = {name: c for name, c in connectors.items() if c.base_url.strip()}
        self._logger = logger
        self._http_client = http_client or _http_client
        self._clients: dict[str, httpx.AsyncClient] = {}
        self._cards: dict[str, AgentCard] = {}
        self._releases: set[asyncio.Task[None]] = set()

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._connectors)

    async def describe(self, name: str) -> PeerAgent:
        connector: A2aConnector = self._connectors[name]
        resolver = A2ACardResolver(self._client(name), connector.base_url.rstrip("/"))
        card: AgentCard = await resolver.get_agent_card()
        self._cards[name] = card
        if card.name != name:
            self._logger.warning(f"Agent '{name}' calls itself '{card.name}' in its card")
        return PeerAgent(
            name=name,
            description=card.description,
            skills=tuple(
                AgentSkill(s.id, s.name, s.description, tuple(s.tags), tuple(s.examples))
                for s in card.skills
            ),
        )

    async def ask(
        self, request: PeerRequest, progress: ProgressListener | None = None
    ) -> PeerReply:
        try:
            run: PeerRun = await self._send(request, progress)
        except Exception as exception:
            self._logger.warning(f"Agent '{request.agent}' did not answer: {exception}")
            return PeerReply(request.agent, PeerOutcome.UNREACHABLE, str(exception))
        if run.state is None:
            return PeerReply(request.agent, PeerOutcome.FAILED, "The agent sent no task back.")
        outcome: PeerOutcome = OUTCOMES.get(run.state, PeerOutcome.FAILED)
        return PeerReply(request.agent, outcome, run.text(outcome))

    async def close(self) -> None:
        if self._releases:
            await asyncio.wait(self._releases)
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()

    async def _send(self, request: PeerRequest, progress: ProgressListener | None) -> PeerRun:
        card: AgentCard = self._cards.get(request.agent) or await self._card(request.agent)
        config = ClientConfig(httpx_client=self._client(request.agent), streaming=True)
        task = PeerTask(
            await create_client(card, client_config=config), request.agent, self._logger
        )
        following = asyncio.create_task(task.follow(_message(request), progress))
        try:
            await asyncio.wait({following})
        finally:
            if not task.settled:
                await self._release(task, following)
        return following.result()

    async def _release(self, task: PeerTask, following: asyncio.Task[PeerRun]) -> None:
        releasing = asyncio.create_task(task.release(following))
        self._releases.add(releasing)
        releasing.add_done_callback(self._releases.discard)
        await asyncio.wait({releasing})

    async def _card(self, name: str) -> AgentCard:
        await self.describe(name)
        return self._cards[name]

    def _client(self, name: str) -> httpx.AsyncClient:
        if name not in self._clients:
            self._clients[name] = self._http_client(self._connectors[name])
        return self._clients[name]


def peer_context(conversation: str, agent: str) -> str:
    return str(uuid.uuid5(PEER_CONTEXTS, f"{conversation}:{agent}"))


def _message(request: PeerRequest) -> Message:
    message = new_text_message(request.message, role=Role.ROLE_USER)
    message.context_id = peer_context(request.conversation, request.agent)
    message.metadata.update({AUTO_APPROVE_KEY: True, MODEL_KEY: request.model})
    return message


def _http_client(connector: A2aConnector) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=float(connector.timeout))
