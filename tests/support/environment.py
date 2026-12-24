import pytest

REQUIRED: dict[str, str] = {
    "TOOLBOX_URL": "http://127.0.0.1:9/mcp",
    "DATABASE_HOST": "127.0.0.1",
    "DATABASE_PORT": "9",
    "DATABASE_NAME": "agent_runtime",
    "DATABASE_USER": "test",
    "DATABASE_PASSWORD": "test",
    "OIDC_ISSUER": "https://sso.example.com/realms/example",
    "OIDC_JWKS_URL": "https://sso.example.com/realms/example/certs",
    "OIDC_TOKEN_URL": "https://sso.example.com/realms/example/token",
    "OIDC_CLIENT_ID": "agent-assistant",
    "OIDC_CLIENT_SECRET": "test",
    "LLM_GATEWAY_URL": "http://llm-gateway:4000/v1",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "",
}

DEFAULTED: tuple[str, ...] = (
    "APP_ENV",
    "AGENT",
    "AGENTS_DIR",
    "CONFIGURATION_DIR",
    "LOG_LEVEL",
    "WEB_BASE_PATH",
    "WEB_DOCS",
    "APP_ROOT_PATH",
    "APP_REQUIRED_ROLE",
    "OIDC_AUDIENCE",
    "MAX_CONCURRENT_STREAMS",
    "AGENT_ANSWER_DELIVERY",
    "A2A_URL",
    "A2A_TASK_TTL",
    "CONVERSATION_TTL",
    "LLM_GATEWAY_API_KEY",
    "MCP_REFRESH_INTERVAL",
    "MCP_RETRY_DELAY",
    "MCP_MAX_RETRY_DELAY",
)


def apply_test_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in DEFAULTED:
        monkeypatch.delenv(key, raising=False)
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)
