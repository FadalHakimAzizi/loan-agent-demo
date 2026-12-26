"""The MCP client adapter for the credit bureau (feature 002).

It converts the bureau's MCP tools into Groq function tools without parameters, and it adds the NIK
and the name itself when a tool is called, so the AI can never choose whom to look up (FR-003).
A bureau that cannot be reached is a failed tool result, never a failed run (FR-009).
"""

import asyncio
import logging
import shlex
import sys
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Literal

from mcp import Client, MCPError, RequestTimeoutError, StdioServerParameters
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
from mcp.types import Tool
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.settings import Settings

logger = logging.getLogger(__name__)

# Our own descriptions are used only when the bureau cannot be reached.
BUREAU_TOOLS = {
    "verify_identity": "Check whether the applicant's name matches the NIK at the credit bureau.",
    "get_credit_report": "Get the applicant's credit report from the credit bureau.",
    "list_active_loans": "List the applicant's active loans at the credit bureau.",
}
_SUCCESS = {
    "verify_identity": {"match", "identity_mismatch"},
    "get_credit_report": {"found"},
    "list_active_loans": {"found"},
}
_FAILURES = {
    "not_found",
    "identity_mismatch",
    "invalid_request",
    "unauthorized",
    "temporarily_unavailable",
}

Rupiah = Annotated[int, Field(strict=True, ge=0, le=999_999_999_999_999)]
Count = Annotated[int, Field(strict=True, ge=0, le=10_000)]


class CreditReport(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    thin_file: bool
    credit_score: Annotated[int, Field(strict=True, ge=300, le=850)] | None
    credit_file_age_months: Count
    late_payments_24_months: Count
    worst_days_past_due_24_months: Count
    report_date: date


class ActiveLoan(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    lender: Annotated[str, Field(max_length=100)]
    outstanding_balance: Rupiah
    monthly_installment: Rupiah
    status: Literal["current", "overdue"]
    days_overdue: Count


class ActiveLoans(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    loans: Annotated[list[ActiveLoan], Field(max_length=50)]
    total_monthly_installments: Rupiah
    highest_days_overdue: Count


@dataclass(frozen=True)
class BureauAnswer:
    result: str
    ok: bool
    facts: CreditReport | ActiveLoans | None = None


@dataclass(frozen=True)
class Person:
    nik: str
    full_name: str


class Bureau:
    """The bureau during one attempt. `client` is None when no connection could be made."""

    def __init__(self, client: Client | None, tools: dict[str, Tool], timeout: float) -> None:
        self._client = client
        self._tools = tools
        self._timeout = timeout

    def definitions(self) -> list[dict]:
        return [
            to_groq_tool(name, tool.description if (tool := self._tools.get(name)) else fallback)
            for name, fallback in BUREAU_TOOLS.items()
        ]

    async def call(self, name: str, person: Person) -> BureauAnswer:
        if self._client is None or name not in self._tools:
            return BureauAnswer("temporarily_unavailable", ok=False)
        try:
            result = await self._client.call_tool(
                name,
                {"nik": person.nik, "full_name": person.full_name},
                read_timeout_seconds=self._timeout,
            )
        except RequestTimeoutError:
            return BureauAnswer("timeout", ok=False)
        except MCPError as exc:
            logger.warning("The bureau call %s failed: %s", name, type(exc).__name__)
            return BureauAnswer("temporarily_unavailable", ok=False)
        if result.is_error:
            return BureauAnswer("temporarily_unavailable", ok=False)
        return _read_answer(name, result.structured_content)


def to_groq_tool(name: str, description: str | None) -> dict:
    """A function tool that the AI calls without any input."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description or BUREAU_TOOLS.get(name, name),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
    }


def _read_answer(name: str, content: dict[str, Any] | None) -> BureauAnswer:
    result = content.get("result") if content else None
    if result in _SUCCESS[name]:
        try:
            match name:
                case "get_credit_report":
                    return BureauAnswer(
                        result, True, CreditReport.model_validate(content.get("report"))
                    )
                case "list_active_loans":
                    return BureauAnswer(result, True, ActiveLoans.model_validate(content))
                case _:
                    return BureauAnswer(result, True)
        except ValidationError as exc:
            # Only field names and error types: the content may hold personal data.
            fields = [".".join(map(str, error["loc"])) for error in exc.errors()]
            logger.warning("The bureau answer to %s has invalid fields: %s", name, fields)
            return BureauAnswer("invalid_answer", ok=False)
    if result in _FAILURES:
        return BureauAnswer(result, ok=False)
    return BureauAnswer("invalid_answer", ok=False)


@asynccontextmanager
async def open_bureau(settings: Settings) -> AsyncIterator[Bureau]:
    timeout = settings.bureau_timeout_seconds
    async with AsyncExitStack() as stack:
        if settings.bureau_url:
            key = settings.bureau_access_key
            http = await stack.enter_async_context(
                create_mcp_http_client(
                    headers={"Authorization": f"Bearer {key.get_secret_value()}"} if key else None
                )
            )
            target = streamable_http_client(
                settings.bureau_url, http_client=http, keep_open_on_network_error=True
            )
        else:
            program, *arguments = shlex.split(settings.bureau_command)
            target = StdioServerParameters(
                command=sys.executable if program == "python" else program, args=arguments
            )
        async with connect_bureau(target, timeout) as bureau:
            yield bureau


@asynccontextmanager
async def connect_bureau(target: Any, timeout: float) -> AsyncIterator[Bureau]:
    """Connect once and list the tools. Without a connection, every bureau tool call fails."""
    stack = AsyncExitStack()
    client, tools = None, {}
    try:
        async with asyncio.timeout(timeout):
            client = await stack.enter_async_context(Client(target, read_timeout_seconds=timeout))
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
    except Exception as exc:  # A missing program, a refused connection, or an ExceptionGroup.
        logger.warning("The credit bureau cannot be reached: %s", type(exc).__name__)
        client, tools = None, {}
    try:
        yield Bureau(client, tools, timeout)
    except BaseException:
        # The client must see the exception, for example the cancellation at the time limit.
        # Closing it as if nothing had happened never returns.
        await _close(stack, *sys.exc_info())
        raise
    await _close(stack, None, None, None)


async def _close(stack: AsyncExitStack, *exc_info: Any) -> None:
    try:
        await stack.__aexit__(*exc_info)
    except Exception as exc:  # Closing a lost connection must not end the run.
        logger.warning("Closing the bureau connection failed: %s", type(exc).__name__)
