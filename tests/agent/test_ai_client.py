"""The Groq client against a fake HTTP transport: no key, no network."""

import asyncio
import json
from collections.abc import Callable

import groq
import httpx
import pytest
from pydantic import SecretStr

from app.agent.ai_client import (
    AiCallFailed,
    AiReply,
    GroqClient,
    InjectionAnswer,
    InvalidToolCall,
    TokenUsage,
    open_groq,
    service_host,
)
from app.settings import Settings

SETTINGS = Settings(_env_file=None, database_url="postgresql://unused", llm_effort="low")
MESSAGES = [{"role": "user", "content": "data"}]
TOOLS = [{"type": "function", "function": {"name": "evaluate_policy", "parameters": {}}}]
COMPLETION = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "created": 1,
    "model": "openai/gpt-oss-120b",
    "choices": [
        {
            "index": 0,
            "finish_reason": "tool_calls",
            "message": {
                "role": "assistant",
                "content": None,
                "reasoning": "Cek kebijakan.",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "evaluate_policy", "arguments": "{}"},
                    }
                ],
            },
        }
    ],
    "usage": {
        "prompt_tokens": 900,
        "completion_tokens": 50,
        "total_tokens": 950,
        "prompt_tokens_details": {"cached_tokens": 640},
    },
}


def complete(answer: Callable[[httpx.Request], httpx.Response]) -> tuple[AiReply, list]:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return answer(request)

    async def run() -> AiReply:
        http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        async with groq.AsyncGroq(api_key="not-a-key", max_retries=0, http_client=http) as sdk:
            return await GroqClient(sdk, SETTINGS).complete(MESSAGES, TOOLS)

    try:
        return asyncio.run(run()), requests
    finally:
        assert len(requests) == 1, "Every call must be exactly one request."


def ask(
    answer: Callable[[httpx.Request], httpx.Response], question: Callable[[GroqClient], object]
) -> tuple[object, list[httpx.Request]]:
    """Like complete(), for the other requests of the client."""
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return answer(request)

    async def run() -> object:
        http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        async with groq.AsyncGroq(api_key="not-a-key", max_retries=0, http_client=http) as sdk:
            return await question(GroqClient(sdk, SETTINGS))

    return asyncio.run(run()), requests


def failure(status: int, body: object = None, headers: dict | None = None) -> AiCallFailed:
    with pytest.raises(AiCallFailed) as caught:
        complete(lambda _request: httpx.Response(status, json=body or {}, headers=headers))
    return caught.value


def test_an_answer_is_read_completely() -> None:
    reply, _ = complete(lambda _request: httpx.Response(200, json=COMPLETION))
    assert reply.finish_reason == "tool_calls"
    assert reply.reasoning == "Cek kebijakan."
    assert [(call.id, call.name, call.arguments) for call in reply.tool_calls] == [
        ("call_1", "evaluate_policy", "{}")
    ]
    assert reply.usage == TokenUsage(input=900, cached_input=640, output=50)


def test_an_answer_without_cache_details_counts_zero_cached_tokens() -> None:
    usage = {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6}
    reply, _ = complete(lambda _request: httpx.Response(200, json={**COMPLETION, "usage": usage}))
    assert reply.usage == TokenUsage(input=5, cached_input=0, output=1)


def test_the_request_follows_the_rules_for_groq() -> None:
    _, requests = complete(lambda _request: httpx.Response(200, json=COMPLETION))
    sent = json.loads(requests[0].content)
    assert sent == {
        "model": "openai/gpt-oss-120b",
        "messages": MESSAGES,
        "tools": TOOLS,
        "tool_choice": "required",
        "reasoning_effort": "low",
        "max_completion_tokens": 2048,
        "temperature": 0.2,
    }


def test_the_sdk_does_not_retry_out_of_sight(monkeypatch: pytest.MonkeyPatch) -> None:
    given = {}

    class Recorded(groq.AsyncGroq):
        def __init__(self, **options: object) -> None:
            given.update(options)
            super().__init__(**options)

    async def run() -> None:
        monkeypatch.setattr(groq, "AsyncGroq", Recorded)
        settings = Settings(
            _env_file=None, database_url="postgresql://unused", groq_api_key="not-a-key"
        )
        async with open_groq(settings) as client:
            assert isinstance(client, GroqClient)

    asyncio.run(run())
    assert given == {"api_key": "not-a-key", "max_retries": 0}


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_a_network_problem_is_temporary(error: type[httpx.TransportError]) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise error("no connection", request=request)

    with pytest.raises(AiCallFailed) as caught:
        complete(refuse)
    assert caught.value.code == "connection_error"
    assert caught.value.temporary


def test_a_rate_limit_carries_the_waiting_time() -> None:
    limited = failure(429, headers={"retry-after": "7"})
    assert (limited.code, limited.retry_after, limited.temporary) == ("rate_limited", 7.0, True)


@pytest.mark.parametrize("headers", [{}, {"retry-after": "soon"}, {"retry-after": "-1"}])
def test_a_rate_limit_without_a_usable_waiting_time(headers: dict) -> None:
    assert failure(429, headers=headers).retry_after is None


@pytest.mark.parametrize("status", [500, 502, 503])
def test_a_server_error_is_temporary(status: int) -> None:
    broken = failure(status)
    assert (broken.code, broken.temporary) == ("service_error", True)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 413, 422])
def test_a_refused_request_is_not_temporary(status: int) -> None:
    refused = failure(status, {"error": {"message": "failed_generation is only in the text"}})
    assert (refused.code, refused.temporary) == ("request_refused", False)


@pytest.mark.parametrize("generated", ["approve", {"reason": "not valid JSON"}, ""])
def test_an_invalid_tool_call_is_recognized_by_the_field(generated: object) -> None:
    body = {"error": {"message": "x", "failed_generation": generated}}
    with pytest.raises(InvalidToolCall) as caught:
        complete(lambda _request: httpx.Response(400, json=body))
    assert caught.value.generated == generated


def check_answer(content: str | None, finish_reason: str = "stop") -> dict:
    message = {"role": "assistant", "content": content, "reasoning": "Hanya tujuan."}
    return {
        **COMPLETION,
        "model": "openai/gpt-oss-20b",
        "choices": [{"index": 0, "finish_reason": finish_reason, "message": message}],
    }


def test_the_injection_check_sends_only_the_text_and_asks_for_one_boolean() -> None:
    answer, requests = ask(
        lambda _request: httpx.Response(200, json=check_answer('{"possible_injection": true}')),
        lambda client: client.check_injection('Modal "usaha"'),
    )
    usage = TokenUsage(input=900, cached_input=640, output=50)
    assert answer == InjectionAnswer(True, "Hanya tujuan.", usage)

    (request,) = requests
    sent = json.loads(request.content)
    system, user = sent.pop("messages")
    assert (system["role"], user["role"]) == ("system", "user")
    assert json.loads(user["content"]) == {"purpose": 'Modal "usaha"'}
    schema = sent.pop("response_format")["json_schema"]
    assert schema["strict"] is True
    assert schema["schema"]["required"] == ["possible_injection"]
    assert schema["schema"]["additionalProperties"] is False
    assert sent == {
        "model": "openai/gpt-oss-20b",
        "reasoning_effort": "low",
        "max_completion_tokens": 1024,
        "temperature": 0,
    }


@pytest.mark.parametrize(
    ("content", "finish_reason"),
    [
        ('{"possible_injection": true}', "length"),
        ('{"possible_injection": "yes"}', "stop"),
        ('{"other": true}', "stop"),
        ("[]", "stop"),
        ("ya", "stop"),
        (None, "stop"),
    ],
)
def test_an_unreadable_injection_answer_is_no_answer(content: str | None, finish_reason: str):
    answer, _ = ask(
        lambda _request: httpx.Response(200, json=check_answer(content, finish_reason)),
        lambda client: client.check_injection("Modal usaha"),
    )
    assert answer.possible_injection is None


def models(*names: str) -> dict:
    return {
        "object": "list",
        "data": [{"id": n, "object": "model", "created": 1, "owned_by": "x"} for n in names],
    }


def test_the_access_check_uses_no_tokens() -> None:
    available = models("openai/gpt-oss-120b", "openai/gpt-oss-20b", "other")
    _, requests = ask(
        lambda _request: httpx.Response(200, json=available), lambda client: client.check_access()
    )
    assert [(r.method, r.url.path) for r in requests] == [("GET", "/openai/v1/models")]


def test_the_access_check_reports_a_model_that_is_gone() -> None:
    available = models("openai/gpt-oss-120b")
    with pytest.raises(AiCallFailed, match="gpt-oss-20b is not available"):
        ask(
            lambda _request: httpx.Response(200, json=available),
            lambda client: client.check_access(),
        )


def test_the_access_check_reports_a_refused_key() -> None:
    with pytest.raises(AiCallFailed) as caught:
        ask(lambda _request: httpx.Response(401, json={}), lambda client: client.check_access())
    assert caught.value.code == "request_refused"


def test_the_host_of_the_service_is_the_one_in_use(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_BASE_URL", raising=False)
    assert service_host() == "api.groq.com"
    monkeypatch.setenv("GROQ_BASE_URL", "http://127.0.0.1:8099")
    assert service_host() == "127.0.0.1"


def test_a_regular_test_cannot_reach_the_ai_service(ai_service_calls: list[str]) -> None:
    async def run() -> None:
        settings = SETTINGS.model_copy(update={"groq_api_key": SecretStr("not-a-key")})
        async with open_groq(settings) as client:
            await client.complete(MESSAGES, TOOLS)

    with pytest.raises(AiCallFailed) as caught:
        asyncio.run(run())
    assert caught.value.code == "connection_error"
    assert ai_service_calls == ["api.groq.com"], "The call must be on record to fail the test."
    ai_service_calls.clear()  # This test did it on purpose.
