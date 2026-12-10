import json
from time import monotonic
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr

from backend.app.config import Settings
from backend.app.llm import Groq, ModelRateLimited
from backend.app.rate_limits import GroqRateLimits, seconds
from backend.app.schemas import Decision


@pytest.mark.parametrize(
    "status, body",
    [(429, None), (400, {"error": {"code": "json_validate_failed"}})],
)
async def test_model_routing_retries_and_reports_real_usage_shape(monkeypatch, status, body):
    responses = []

    def respond(request):
        responses.append(json.loads(request.content))
        if len(responses) == 1:
            return httpx.Response(status, json=body, headers={"Retry-After": "12"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"tool":"observe_page","reason":"Read page"}'}}
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
            },
        )

    original = httpx.AsyncClient
    monkeypatch.setattr(
        "backend.app.llm.httpx.AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs),
    )
    sleep = AsyncMock()
    monkeypatch.setattr("backend.app.llm.asyncio.sleep", sleep)
    settings = Settings(
        groq_api_key=SecretStr("test-key"), max_tokens=9000, max_requests=1 if status == 429 else 2
    )
    sink = AsyncMock()

    router = Groq(settings, sink)
    action = await router.ask(Decision, "Observe", {}, reason="repeated failure")
    assert action.tool == "observe_page"
    assert all(request["model"] == settings.complex_model for request in responses)
    assert responses[0]["response_format"]["type"] == "json_schema"
    request_schema = responses[0]["response_format"]["json_schema"]
    assert request_schema["strict"] is True
    assert set(request_schema["schema"]["required"]) == set(Decision.model_fields)
    assert "default" not in request_schema["schema"]["properties"]["concern"]
    if status == 400:
        assert responses[1]["messages"][0]["content"] != responses[0]["messages"][0]["content"]
    assert router.errors == 1
    assert router.requests == 2
    assert router.budgeted_requests == (1 if status == 429 else 2)
    if status == 429:
        assert router.tokens == 17
        assert sleep.await_args.args[0] == pytest.approx(12, abs=0.5)
    assert sink.await_args.args[1]["total_tokens"] == 17


async def test_long_retry_delay_is_shared_and_respects_deadline(monkeypatch):
    responses = []

    def respond(request):
        responses.append(json.loads(request.content)["model"])
        return httpx.Response(429, headers={"Retry-After": "28"})

    original = httpx.AsyncClient
    monkeypatch.setattr(
        "backend.app.llm.httpx.AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs),
    )
    sleep = AsyncMock()
    monkeypatch.setattr("backend.app.llm.asyncio.sleep", sleep)
    settings = Settings(groq_api_key=SecretStr("test-key"))
    limits = GroqRateLimits()
    first = Groq(settings, AsyncMock(), rate_limits=limits, deadline=monotonic() + 10)
    second = Groq(settings, AsyncMock(), rate_limits=limits, deadline=monotonic() + 10)

    for model in (first, second):
        with pytest.raises(ModelRateLimited, match="after the available model time"):
            await model.ask(Decision, "Inspect", {}, reason="routine")
    assert responses == [settings.routine_model]
    assert first.tokens == first.budgeted_requests == second.requests == 0
    sleep.assert_not_awaited()


async def test_provider_token_headers_wait_before_next_request(monkeypatch):
    responses = []

    def respond(_request):
        responses.append(True)
        return httpx.Response(
            200,
            headers={
                "x-ratelimit-remaining-tokens": "5",
                "x-ratelimit-reset-tokens": "12s",
            },
            json={
                "choices": [
                    {"message": {"content": '{"tool":"observe_page","reason":"Read page"}'}}
                ],
                "usage": {"total_tokens": 17},
            },
        )

    original = httpx.AsyncClient
    monkeypatch.setattr(
        "backend.app.llm.httpx.AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs),
    )
    sleep = AsyncMock()
    monkeypatch.setattr("backend.app.llm.asyncio.sleep", sleep)
    settings = Settings(groq_api_key=SecretStr("test-key"))
    sink = AsyncMock()
    model = Groq(settings, sink, deadline=monotonic() + 20)
    await model.ask(Decision, "Inspect", {}, reason="routine")
    await model.ask(Decision, "Inspect again", {}, reason="routine")
    assert sleep.await_count == 1
    assert sleep.await_args.args[0] == pytest.approx(12, abs=0.5)
    assert sink.await_args_list[1].args[0] == "model_wait"
    assert len(responses) == 2


@pytest.mark.parametrize(
    "header, expected", [("2m59.56s", 179.56), ("1h2m", 3720), ("0.5", 0.5), ("", 0)]
)
def test_rate_limit_duration(header, expected):
    assert seconds(header) == pytest.approx(expected)
