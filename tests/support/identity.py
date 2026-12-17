from datetime import UTC, datetime
from typing import Any

import httpx
from pycraftcore.jwt import InvalidTokenException, TokenClaims
from pycraftcore.oidc import ClientCredentialsSettings, ResourceServerSettings

from agent_runtime.adapter.outbound.llm.enum.answer_delivery import AnswerDelivery
from bootstrap.configuration.server_parameters import ServerParameters

TOKEN: str = "test"
SIGNED_IN: dict[str, str] = {"Authorization": f"Bearer {TOKEN}"}
ROLE: str = "agent:assistant"


class AcceptingTokens:
    def __init__(self, roles: frozenset[str] = frozenset({ROLE})) -> None:
        self._roles = roles

    @classmethod
    def of(cls, settings: ResourceServerSettings, http: Any) -> AcceptingTokens:
        return cls()

    async def verify(self, token: str) -> TokenClaims:
        if token != TOKEN:
            raise InvalidTokenException("the token is not valid")
        return TokenClaims(
            subject="a1b2", issued_at=datetime.now(UTC), username="you", roles=self._roles
        )


class StaticTokenProvider:
    @classmethod
    def of(cls, settings: ClientCredentialsSettings, http: Any) -> StaticTokenProvider:
        return cls()

    async def access_token(self) -> str:
        return TOKEN


def server_parameters(max_concurrent_streams: int = 3) -> ServerParameters:
    return ServerParameters(
        max_concurrent_streams=max_concurrent_streams,
        answer_delivery=AnswerDelivery.STREAM,
        resource_server=ResourceServerSettings(
            "https://sso.example.com/realms/example",
            "https://sso.example.com/realms/example/certs",
            "homelab-api",
            ROLE,
        ),
        client=ClientCredentialsSettings(
            "https://sso.example.com/realms/example/token", "agent-assistant", "test"
        ),
    )


def signed(connector: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=float(connector.timeout), headers=SIGNED_IN)
