import httpx

from agent_runtime.adapter.outbound.llm.answered_by_header import AnsweredByHeader
from agent_runtime.adapter.outbound.llm.answered_by_recorder import ContextAnsweredByRecorder
from agent_runtime.domain.turn.answered_by import AnsweredBy


def _gateway(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/fails"):
        return httpx.Response(500)
    return httpx.Response(200, headers={"x-agent-llm-model": "nvidia/lightning"}, json={})


async def test_each_gateway_answer_records_the_model_that_answered() -> None:
    recorder = ContextAnsweredByRecorder()
    client = AnsweredByHeader(recorder).listen_to(
        httpx.AsyncClient(transport=httpx.MockTransport(_gateway), base_url="http://llm")
    )

    with recorder.scope() as answers:
        await client.post("/v1/chat/completions")
        await client.post("/v1/fails")
        async with client.stream("POST", "/v1/chat/completions") as response:
            await response.aread()

    assert answers.answered_by() == AnsweredBy(("nvidia/lightning",))
    await client.aclose()
