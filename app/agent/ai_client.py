"""The Groq Chat Completions client (AGENTS.md section 6).

It makes exactly one request per call and turns the SDK's typed exceptions into the few cases the
agent loop has to handle. The loop does the waiting and the retries, so that every call is in the
trace.
"""

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import groq
import httpx
from groq.types.chat import ChatCompletion

from app.agent.prompts import injection_check_messages
from app.settings import Settings

TEMPERATURE = 0.2
_INJECTION_CHECK_MAX_TOKENS = 1024  # Most of it is room for reasoning.
_INJECTION_CHECK_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "injection_check",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"possible_injection": {"type": "boolean"}},
            "required": ["possible_injection"],
            "additionalProperties": False,
        },
    },
}

AiFailureCode = Literal["connection_error", "rate_limited", "service_error", "request_refused"]


@dataclass(frozen=True)
class TokenUsage:
    input: int = 0
    cached_input: int = 0
    output: int = 0


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class AiReply:
    finish_reason: str
    content: str | None = None
    reasoning: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: TokenUsage = TokenUsage()


@dataclass(frozen=True)
class InjectionAnswer:
    """`possible_injection` is None when the model's answer cannot be read."""

    possible_injection: bool | None
    reasoning: str | None = None
    usage: TokenUsage = TokenUsage()


class AiCallFailed(Exception):
    """The AI service gave no answer. Temporary failures may get a second attempt (FR-018)."""

    def __init__(self, code: AiFailureCode, detail: str, retry_after: float | None = None) -> None:
        self.code = code
        self.detail = detail
        self.retry_after = retry_after
        super().__init__(f"{code}: {detail}")

    @property
    def temporary(self) -> bool:
        return self.code != "request_refused"


class InvalidToolCall(Exception):
    """The model wrote a tool call that Groq refused, or did not call a tool at all."""

    def __init__(self, generated: Any) -> None:
        self.generated = generated
        super().__init__("The model did not generate a valid tool call.")


class AiClient(Protocol):
    async def complete(self, messages: list[dict], tools: list[dict]) -> AiReply: ...

    async def check_injection(self, purpose: str) -> InjectionAnswer: ...


class GroqClient:
    def __init__(self, sdk: groq.AsyncGroq, settings: Settings) -> None:
        self._sdk = sdk
        self._settings = settings

    async def complete(self, messages: list[dict], tools: list[dict]) -> AiReply:
        with _typed_failures():
            completion = await self._sdk.chat.completions.create(
                model=self._settings.llm_model,
                messages=messages,
                tools=tools,
                tool_choice="required",
                reasoning_effort=self._settings.llm_effort,
                max_completion_tokens=self._settings.llm_max_completion_tokens,
                temperature=TEMPERATURE,
            )
        return _reply(completion)

    async def check_injection(self, purpose: str) -> InjectionAnswer:
        """Ask a small model whether the text tries to give instructions (feature 005)."""
        with _typed_failures():
            completion = await self._sdk.chat.completions.create(
                model=self._settings.injection_check_model,
                messages=injection_check_messages(purpose),
                response_format=_INJECTION_CHECK_FORMAT,
                reasoning_effort="low",
                max_completion_tokens=_INJECTION_CHECK_MAX_TOKENS,
                temperature=0,
            )
        reply = _reply(completion)
        return InjectionAnswer(_possible_injection(reply), reply.reasoning, reply.usage)

    async def check_access(self) -> None:
        """Raise AiCallFailed when the key or a model cannot be used. It costs no tokens."""
        with _typed_failures():
            available = {model.id for model in (await self._sdk.models.list()).data}
        for model in (self._settings.llm_model, self._settings.injection_check_model):
            if model not in available:
                raise AiCallFailed("request_refused", f"the model {model} is not available")


@contextmanager
def _typed_failures() -> Iterator[None]:
    try:
        yield
    except groq.APIConnectionError as exc:  # Includes APITimeoutError.
        raise AiCallFailed("connection_error", type(exc).__name__) from exc
    except groq.RateLimitError as exc:
        raise AiCallFailed("rate_limited", "HTTP 429", _retry_after(exc.response)) from exc
    except groq.APIStatusError as exc:
        error = exc.body.get("error") if isinstance(exc.body, dict) else None
        if isinstance(error, dict) and "failed_generation" in error:
            raise InvalidToolCall(error["failed_generation"]) from exc
        code = "service_error" if exc.status_code >= 500 else "request_refused"
        raise AiCallFailed(code, f"HTTP {exc.status_code}") from exc
    except groq.GroqError as exc:
        raise AiCallFailed("request_refused", type(exc).__name__) from exc


def _possible_injection(reply: AiReply) -> bool | None:
    if reply.finish_reason != "stop":
        return None
    try:
        answer = json.loads(reply.content or "")["possible_injection"]
    except (ValueError, KeyError, TypeError):
        return None
    return answer if isinstance(answer, bool) else None


def _retry_after(response: httpx.Response) -> float | None:
    try:
        seconds = float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return None
    return seconds if seconds >= 0 else None


def _reply(completion: ChatCompletion) -> AiReply:
    choice = completion.choices[0]
    usage = completion.usage
    details = usage.prompt_tokens_details if usage else None
    return AiReply(
        finish_reason=choice.finish_reason,
        content=choice.message.content,
        reasoning=choice.message.reasoning,
        tool_calls=[
            ToolCall(call.id, call.function.name, call.function.arguments)
            for call in choice.message.tool_calls or []
        ],
        usage=TokenUsage(
            input=usage.prompt_tokens,
            cached_input=(details.cached_tokens or 0) if details else 0,
            output=usage.completion_tokens,
        )
        if usage
        else TokenUsage(),
    )


def service_host() -> str:
    """Where the SDK sends its requests. GROQ_BASE_URL can point it at something else than Groq."""
    return groq.AsyncGroq(api_key="unused").base_url.host


@asynccontextmanager
async def open_groq(settings: Settings) -> AsyncIterator[GroqClient]:
    """Open a client for one attempt. The caller has checked that a key is configured."""
    assert settings.groq_api_key is not None
    async with groq.AsyncGroq(
        api_key=settings.groq_api_key.get_secret_value(), max_retries=0
    ) as sdk:
        yield GroqClient(sdk, settings)
