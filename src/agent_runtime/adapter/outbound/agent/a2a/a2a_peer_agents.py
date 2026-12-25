import uuid
from collections.abc import Callable, Mapping
from dataclasses import replace

import httpx
from pycraftcore.a2a import (
    A2aCard,
    A2aMessage,
    A2aReply,
    A2aTaskState,
    A2aUpdate,
    A2aUpdateListener,
)
from pycraftcore.a2a.adapter import SdkA2aClient
from pycraftcore.application_configuration.model import A2aConnector
from pycraftcore.logger.port import Logger

from agent_runtime.adapter.outbound.agent.a2a.peer_answered_by import peer_answered_by
from agent_runtime.adapter.outbound.agent.a2a.peer_outcome import peer_outcome
from agent_runtime.adapter.outbound.agent.a2a.peer_progress import peer_progress
from agent_runtime.application.port.outbound.answered_by_recorder import AnsweredByRecorder
from agent_runtime.application.port.outbound.peer_agents import ProgressListener
from agent_runtime.domain.a2a.turn_options import AUTO_APPROVE_KEY, MODEL_KEY, THINKING_KEY
from agent_runtime.domain.agent.agent_skill import AgentSkill
from agent_runtime.domain.agent.peer_agent import PeerAgent
from agent_runtime.domain.agent.peer_reply import PeerOutcome, PeerReply, PeerRequest
from agent_runtime.domain.event.progress import Progress

PEER_CONTEXTS: uuid.UUID = uuid.uuid5(uuid.NAMESPACE_URL, "urn:agent-runtime:peer-context")


class A2aPeerAgents:
    def __init__(
        self,
        connectors: Mapping[str, A2aConnector],
        logger: Logger,
        http_client: Callable[[A2aConnector], httpx.AsyncClient] | None = None,
        answered_by: AnsweredByRecorder | None = None,
    ) -> None:
        self._connectors = {name: c for name, c in connectors.items() if c.base_url.strip()}
        self._logger = logger
        self._http_client = http_client or _http_client
        self._answered_by = answered_by
        self._clients: dict[str, SdkA2aClient] = {}

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._connectors)

    async def describe(self, name: str) -> PeerAgent:
        card: A2aCard = await self._client(name).card()
        return PeerAgent(
            name=name,
            description=card.description,
            skills=tuple(
                AgentSkill(s.id, s.name, s.description, s.tags, s.examples) for s in card.skills
            ),
        )

    async def ask(
        self, request: PeerRequest, progress: ProgressListener | None = None
    ) -> PeerReply:
        try:
            reply: A2aReply = await self._client(request.agent).send(
                _message(request), self._listener(progress)
            )
        except Exception as exception:
            self._logger.warning(f"Agent '{request.agent}' did not answer: {exception}")
            return PeerReply(request.agent, PeerOutcome.UNREACHABLE, str(exception))
        if reply.state is A2aTaskState.UNKNOWN:
            return PeerReply(request.agent, PeerOutcome.FAILED, "The agent sent no task back.")
        return PeerReply(request.agent, peer_outcome(reply.state), reply.text)

    async def close(self) -> None:
        for client in self._clients.values():
            await client.close()
        self._clients.clear()

    def _listener(self, progress: ProgressListener | None) -> A2aUpdateListener:
        async def listen(update: A2aUpdate) -> None:
            if self._answered_by is not None:
                for model in peer_answered_by(update):
                    self._answered_by.record(model)
            step: Progress | None = peer_progress(update) if progress is not None else None
            if progress is not None and step is not None:
                await progress(step)

        return listen

    def _client(self, name: str) -> SdkA2aClient:
        if name not in self._clients:
            connector: A2aConnector = self._connectors[name]
            self._clients[name] = SdkA2aClient(
                replace(connector, name=name), self._logger, self._http_client(connector)
            )
        return self._clients[name]


def peer_context(conversation: str, agent: str) -> str:
    return str(uuid.uuid5(PEER_CONTEXTS, f"{conversation}:{agent}"))


def _message(request: PeerRequest) -> A2aMessage:
    return A2aMessage(
        request.message,
        context_id=peer_context(request.conversation, request.agent),
        metadata={
            AUTO_APPROVE_KEY: True,
            MODEL_KEY: request.model.name,
            THINKING_KEY: request.model.thinking.value,
        },
    )


def _http_client(connector: A2aConnector) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=float(connector.timeout))
