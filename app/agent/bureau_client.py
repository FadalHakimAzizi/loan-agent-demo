"""Lending-side client for the synthetic bureau's MCP tools."""

import asyncio
import json
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import (
    AbstractAsyncContextManager,
    AsyncExitStack,
    asynccontextmanager,
    contextmanager,
    suppress,
)
from typing import Self, TextIO

import httpx2
from mcp import Client, MCPError, StdioServerParameters, stdio_client, types
from mcp.client.streamable_http import streamable_http_client
from pydantic import TypeAdapter, ValidationError

from mcp_bureau.models import (
    ACTIVE_LOANS_RESPONSE,
    CREDIT_REPORT_RESPONSE,
    IDENTITY_RESPONSE,
    ActiveLoansFound,
    CreditReportFound,
    IdentityMatch,
    LookupFailure,
)

DEFAULT_TOOL_TIMEOUT_SECONDS = 10.0


class BureauClientError(RuntimeError):
    """The client could not complete a bureau operation."""


class BureauAuthorizationError(BureauClientError):
    """The HTTP bureau refused the access key."""


class BureauTransportError(BureauClientError):
    """The bureau connection or MCP exchange failed."""


class BureauDeadlineExceeded(BureauClientError):
    """The bureau operation passed its deadline."""


class BureauInvalidResponse(BureauClientError):
    """The bureau reply did not meet the documented result contract."""


def _classify_error(error: Exception) -> BureauClientError | None:
    if isinstance(error, ExceptionGroup):
        # AnyIO reports HTTP worker failures as a group when the SDK context exits.
        translated = []
        for item in error.exceptions:
            failure = _classify_error(item)
            if failure is None:
                return None
            translated.append(failure)
        return next(
            (failure for failure in translated if isinstance(failure, BureauAuthorizationError)),
            translated[0],
        )
    if isinstance(error, BureauClientError):
        return error
    if isinstance(error, (TimeoutError, httpx2.TimeoutException)) or (
        isinstance(error, MCPError) and error.code == types.REQUEST_TIMEOUT
    ):
        return BureauDeadlineExceeded("The bureau operation timed out.")
    if isinstance(error, (MCPError, OSError, httpx2.RequestError)):
        return BureauTransportError("The bureau connection or MCP exchange failed.")
    if isinstance(error, ValidationError):
        return BureauInvalidResponse("The bureau returned an invalid response.")
    return None


@contextmanager
def _translate_errors() -> Iterator[None]:
    try:
        yield
    except Exception as error:
        failure = _classify_error(error)
        if failure is None or failure is error:
            raise
        raise failure from None


async def _check_http_authorization(response: httpx2.Response) -> None:
    # The MCP transport otherwise folds this HTTP status into a generic RPC error.
    if response.status_code == 401:
        raise BureauAuthorizationError("The bureau refused the access key.")


class BureauClient:
    """Discover and call bureau tools using an entered MCP client."""

    def __init__(
        self, client: Client, timeout_seconds: float = DEFAULT_TOOL_TIMEOUT_SECONDS
    ) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds

    @classmethod
    @asynccontextmanager
    async def _connect(cls, client: Client, timeout_seconds: float) -> AsyncIterator[Self]:
        stack = AsyncExitStack()
        with _translate_errors():
            await stack.enter_async_context(client)
        try:
            yield cls(client, timeout_seconds)
        except BaseException:
            # The SDK must see the exception, for example a cancellation by a time limit. Closing
            # as if nothing had happened can hang. The original error matters more than a new one.
            with suppress(Exception):
                await stack.__aexit__(*sys.exc_info())
            raise
        with _translate_errors():
            await stack.aclose()

    @classmethod
    def stdio(
        cls, *, timeout_seconds: float = DEFAULT_TOOL_TIMEOUT_SECONDS, stderr: TextIO | None = None
    ) -> AbstractAsyncContextManager[Self]:
        parameters = StdioServerParameters(command=sys.executable, args=["-m", "mcp_bureau"])
        transport = parameters if stderr is None else stdio_client(parameters, errlog=stderr)
        return cls._connect(
            Client(transport, read_timeout_seconds=timeout_seconds), timeout_seconds
        )

    @classmethod
    @asynccontextmanager
    async def http(
        cls, url: str, access_key: str, *, timeout_seconds: float = DEFAULT_TOOL_TIMEOUT_SECONDS
    ) -> AsyncIterator[Self]:
        headers = {"Authorization": f"Bearer {access_key}"} if access_key else {}
        async with httpx2.AsyncClient(
            headers=headers,
            event_hooks={"response": [_check_http_authorization]},
            timeout=httpx2.Timeout(timeout_seconds + 5, connect=5.0),
            trust_env=False,
        ) as http_client:
            # A lost connection fails the calls, not everything that runs in this context.
            transport = streamable_http_client(
                url, http_client=http_client, keep_open_on_network_error=True
            )
            client = Client(transport, read_timeout_seconds=timeout_seconds)
            async with cls._connect(client, timeout_seconds) as bureau:
                yield bureau

    async def list_tools(self) -> list[types.Tool]:
        with _translate_errors():
            return (await self._client.list_tools()).tools

    async def verify_identity(self, arguments: dict[str, object]) -> IdentityMatch | LookupFailure:
        return await self._call_tool("verify_identity", arguments, IDENTITY_RESPONSE)

    async def get_credit_report(
        self, arguments: dict[str, object]
    ) -> CreditReportFound | LookupFailure:
        return await self._call_tool("get_credit_report", arguments, CREDIT_REPORT_RESPONSE)

    async def list_active_loans(
        self, arguments: dict[str, object]
    ) -> ActiveLoansFound | LookupFailure:
        return await self._call_tool("list_active_loans", arguments, ACTIVE_LOANS_RESPONSE)

    async def _call_tool[T](
        self, tool: str, arguments: dict[str, object], decoder: TypeAdapter[T]
    ) -> T:
        with _translate_errors():
            try:
                async with asyncio.timeout(self._timeout_seconds):
                    reply = await self._client.call_tool(
                        tool, arguments, read_timeout_seconds=self._timeout_seconds
                    )
            except BureauClientError:
                raise
            except RuntimeError:
                # SDK 2.3.0 raises RuntimeError when the advertised output schema fails.
                raise BureauInvalidResponse("The bureau returned an invalid response.") from None

        if reply.is_error or reply.structured_content is None:
            raise BureauInvalidResponse("The bureau returned an invalid response.")
        try:
            return decoder.validate_json(json.dumps(reply.structured_content, allow_nan=False))
        except (TypeError, ValueError):
            raise BureauInvalidResponse("The bureau returned an invalid response.") from None
