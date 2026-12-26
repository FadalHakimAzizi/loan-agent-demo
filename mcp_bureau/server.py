"""Expose the synthetic bureau lookups through the MCP SDK."""

import json
import logging
import re
from asyncio import CancelledError
from datetime import UTC, datetime
from hmac import compare_digest
from time import monotonic_ns

from mcp import MCPError, types
from mcp.server import Server, ServerRequestContext
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from mcp_bureau.lookup import BureauLookup
from mcp_bureau.models import (
    ACTIVE_LOANS_RESPONSE,
    CREDIT_REPORT_RESPONSE,
    IDENTITY_RESPONSE,
    SYNTHETIC_NIK_PATTERN,
    LookupArguments,
)

AUDIT_LOGGER_NAME = "mcp_bureau.audit"
_audit_logger = logging.getLogger(AUDIT_LOGGER_NAME)


def _write_audit(capability: str, masked_nik: str | None, result: str, started_ns: int) -> None:
    entry = {
        "event": "bureau_request",
        "capability": capability,
        "masked_nik": masked_nik,
        "result": result,
        "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "duration_ms": (monotonic_ns() - started_ns) // 1_000_000,
    }
    _audit_logger.info(json.dumps(entry))


def build_server(lookup: BureauLookup) -> Server:
    capabilities = {
        "verify_identity": (
            "Check whether the name matches the NIK.",
            lookup.verify_identity,
            IDENTITY_RESPONSE,
        ),
        "get_credit_report": (
            "Get a credit report after matching identity.",
            lookup.get_credit_report,
            CREDIT_REPORT_RESPONSE,
        ),
        "list_active_loans": (
            "List active loans and their aggregates after matching identity.",
            lookup.list_active_loans,
            ACTIVE_LOANS_RESPONSE,
        ),
    }
    input_schema = LookupArguments.model_json_schema()
    tools = [
        types.Tool(
            name=name,
            description=description,
            input_schema=input_schema,
            output_schema={"type": "object", **result.json_schema(mode="serialization")},
        )
        for name, (description, _, result) in capabilities.items()
    ]

    async def list_tools(
        ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools)

    async def call_tool(
        ctx: ServerRequestContext, params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        capability = capabilities.get(params.name)
        if capability is None:
            raise MCPError(types.INVALID_PARAMS, "Unknown bureau tool.")
        _, handler, _ = capability
        started_ns = monotonic_ns()
        arguments = params.arguments or {}
        nik = arguments.get("nik")
        masked_nik = (
            nik[-4:] if isinstance(nik, str) and re.fullmatch(SYNTHETIC_NIK_PATTERN, nik) else None
        )
        audit_result = "error"
        try:
            outcome = await handler(arguments)
            structured = outcome.model_dump(mode="json")
            response = types.CallToolResult(
                content=[types.TextContent(type="text", text=json.dumps(structured))],
                structured_content=structured,
            )
            audit_result = outcome.result
            return response
        except CancelledError:
            audit_result = "cancelled"
            raise
        except Exception:
            raise MCPError(
                types.INTERNAL_ERROR, "The bureau could not complete the lookup."
            ) from None
        finally:
            _write_audit(params.name, masked_nik, audit_result, started_ns)

    return Server("mcp_bureau", on_list_tools=list_tools, on_call_tool=call_tool)


class BureauAccessKeyError(ValueError):
    """Invalid configuration for the HTTP access key."""


def build_http_app(server: Server, access_key: str) -> ASGIApp:
    if not access_key or not all("!" <= char <= "~" for char in access_key):
        raise BureauAccessKeyError("HTTP mode requires a valid BUREAU_ACCESS_KEY.")
    expected_key = access_key.encode("ascii")
    # The SDK accepts only the host name localhost by default, as a protection of servers without a
    # login against other web pages. Here every call needs the access key, and in a container or in
    # the cloud the server has another name.
    mcp_app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await mcp_app(scope, receive, send)
            return

        started_ns = monotonic_ns()
        authorization = [value for name, value in scope["headers"] if name == b"authorization"]
        if len(authorization) == 1:
            scheme, _, key = authorization[0].partition(b" ")
            if scheme.lower() == b"bearer" and compare_digest(key.lstrip(b" "), expected_key):
                await mcp_app(scope, receive, send)
                return

        _write_audit("http", None, "unauthorized", started_ns)
        response = JSONResponse(
            {"result": "unauthorized", "message": "A valid bureau access key is required."},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
        await response(scope, receive, send)

    return app
