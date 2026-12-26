"""The credit bureau as tools of the agent, on top of the MCP client of feature 002.

It converts the bureau's MCP tools into Groq function tools without parameters, and it adds the NIK
and the name itself when a tool is called, so the AI can never choose whom to look up (FR-003).
A bureau that cannot be reached is a failed tool result, never a failed run (FR-009).
"""

import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Any

from app.agent.bureau_client import (
    BureauAuthorizationError,
    BureauClient,
    BureauClientError,
    BureauDeadlineExceeded,
    BureauInvalidResponse,
)
from app.settings import Settings
from mcp_bureau.models import (
    ActiveLoanList,
    ActiveLoansFound,
    CreditReport,
    CreditReportFound,
    IdentityMatch,
    LookupFailure,
)

logger = logging.getLogger(__name__)

# Our own descriptions are used only when the bureau cannot be reached.
BUREAU_TOOLS = {
    "verify_identity": "Check whether the applicant's name matches the NIK at the credit bureau.",
    "get_credit_report": "Get the applicant's credit report from the credit bureau.",
    "list_active_loans": "List the applicant's active loans at the credit bureau.",
}


@dataclass(frozen=True)
class BureauAnswer:
    result: str
    ok: bool
    facts: CreditReport | ActiveLoanList | None = None


@dataclass(frozen=True)
class Person:
    nik: str
    full_name: str


class Bureau:
    """The bureau during one attempt. Without a client, every call has the result `unreachable`."""

    def __init__(
        self,
        client: BureauClient | None,
        descriptions: dict[str, str | None],
        unreachable: str = "temporarily_unavailable",
    ) -> None:
        self._client = client
        self._descriptions = descriptions
        self._unreachable = unreachable

    def definitions(self) -> list[dict]:
        return [
            to_groq_tool(name, self._descriptions.get(name) or fallback)
            for name, fallback in BUREAU_TOOLS.items()
        ]

    async def call(self, name: str, person: Person) -> BureauAnswer:
        if self._client is None or name not in self._descriptions:
            return BureauAnswer(self._unreachable, ok=False)
        ask = {
            "verify_identity": self._client.verify_identity,
            "get_credit_report": self._client.get_credit_report,
            "list_active_loans": self._client.list_active_loans,
        }[name]
        try:
            reply = await ask({"nik": person.nik, "full_name": person.full_name})
        except BureauClientError as exc:
            logger.warning("The bureau call %s failed: %s", name, type(exc).__name__)
            return BureauAnswer(_failure_result(exc), ok=False)
        match reply:
            case IdentityMatch():
                return BureauAnswer(reply.result, ok=True)
            case CreditReportFound() | ActiveLoansFound():
                return BureauAnswer(reply.result, ok=True, facts=reply.data)
            case LookupFailure():
                # A mismatch answers the identity check; for the other tools it is a failure.
                answered = name == "verify_identity" and reply.result == "identity_mismatch"
                return BureauAnswer(reply.result, ok=answered)


def _failure_result(error: Exception) -> str:
    match error:
        case BureauDeadlineExceeded():
            return "timeout"
        case BureauAuthorizationError():
            return "unauthorized"
        case BureauInvalidResponse():
            return "invalid_answer"
        case _:
            return "temporarily_unavailable"


def to_groq_tool(name: str, description: str) -> dict:
    """A function tool that the AI calls without any input."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
    }


@asynccontextmanager
async def open_bureau(settings: Settings) -> AsyncIterator[Bureau]:
    timeout = settings.bureau_timeout_seconds
    if settings.bureau_url:
        key = settings.bureau_access_key
        connection = BureauClient.http(
            settings.bureau_url, key.get_secret_value() if key else "", timeout_seconds=timeout
        )
    else:
        connection = BureauClient.stdio(timeout_seconds=timeout)
    async with connect_bureau(connection, timeout) as bureau:
        yield bureau


@asynccontextmanager
async def connect_bureau(
    connection: AbstractAsyncContextManager[BureauClient], timeout: float
) -> AsyncIterator[Bureau]:
    """Connect once and list the tools. Without a connection, every bureau tool call fails."""
    stack = AsyncExitStack()
    try:
        async with asyncio.timeout(timeout):
            client = await stack.enter_async_context(connection)
            tools = await client.list_tools()
        bureau = Bureau(client, {tool.name: tool.description for tool in tools})
    except Exception as exc:  # For example a missing program or a refused connection.
        logger.warning("The credit bureau cannot be reached: %s", type(exc).__name__)
        bureau = Bureau(None, {}, unreachable=_failure_result(exc))
    try:
        yield bureau
    except BaseException:
        # The client must see the exception, for example the cancellation at the time limit.
        await _close(stack, *sys.exc_info())
        raise
    await _close(stack, None, None, None)


async def _close(stack: AsyncExitStack, *exc_info: Any) -> None:
    try:
        await stack.__aexit__(*exc_info)
    except Exception as exc:  # Closing a lost connection must not end the run.
        logger.warning("Closing the bureau connection failed: %s", type(exc).__name__)
