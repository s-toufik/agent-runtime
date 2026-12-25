from httpx import AsyncClient, Response

from agent_runtime.application.port.outbound.answered_by_recorder import AnsweredByRecorder

ANSWERED_BY_HEADER: str = "x-agent-llm-model"


class AnsweredByHeader:
    def __init__(self, recorder: AnsweredByRecorder) -> None:
        self._recorder = recorder

    async def __call__(self, response: Response) -> None:
        model: str | None = response.headers.get(ANSWERED_BY_HEADER)
        if model:
            self._recorder.record(model)

    def listen_to(self, client: AsyncClient) -> AsyncClient:
        hooks = client.event_hooks
        client.event_hooks = {**hooks, "response": [*hooks.get("response", []), self]}
        return client
