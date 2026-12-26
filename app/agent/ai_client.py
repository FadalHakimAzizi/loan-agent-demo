"""The Groq Chat Completions client (AGENTS.md section 6).

It makes exactly one request per call and turns the SDK's typed exceptions into the few cases the
agent loop has to handle. The loop does the waiting and the retries, so that every call is in the
trace.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import groq
import httpx
from groq.types.chat import ChatCompletion

from app.settings import Settings

TEMPERATURE = 0.2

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


class GroqClient:
    def __init__(self, sdk: groq.AsyncGroq, settings: Settings) -> None:
        self._sdk = sdk
        self._settings = settings

    async def complete(self, messages: list[dict], tools: list[dict]) -> AiReply:
        try:
            completion = await self._sdk.chat.completions.create(
                model=self._settings.llm_model,
                messages=messages,
                tools=tools,
                tool_choice="required",
                reasoning_effort=self._settings.llm_effort,
                max_completion_tokens=self._settings.llm_max_completion_tokens,
                temperature=TEMPERATURE,
            )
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
        return _reply(completion)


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


@asynccontextmanager
async def open_groq(settings: Settings) -> AsyncIterator[GroqClient]:
    """Open a client for one attempt. The caller has checked that a key is configured."""
    assert settings.groq_api_key is not None
    async with groq.AsyncGroq(
        api_key=settings.groq_api_key.get_secret_value(), max_retries=0
    ) as sdk:
        yield GroqClient(sdk, settings)
