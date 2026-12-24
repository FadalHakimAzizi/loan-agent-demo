"""Expose the synthetic bureau lookups through the MCP SDK."""

import json
from hmac import compare_digest

from mcp import MCPError, types
from mcp.server import Server, ServerRequestContext
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from mcp_bureau.lookup import BureauLookup
from mcp_bureau.models import (
    ACTIVE_LOANS_RESPONSE,
    CREDIT_REPORT_RESPONSE,
    IDENTITY_RESPONSE,
    LookupArguments,
)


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
        outcome = await handler(params.arguments or {})
        structured = outcome.model_dump(mode="json")
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(structured))],
            structured_content=structured,
        )

    return Server("mcp_bureau", on_list_tools=list_tools, on_call_tool=call_tool)


class BureauAccessKeyError(ValueError):
    """Invalid configuration for the HTTP access key."""


def build_http_app(server: Server, access_key: str) -> ASGIApp:
    if not access_key or not all("!" <= char <= "~" for char in access_key):
        raise BureauAccessKeyError("HTTP mode requires a valid BUREAU_ACCESS_KEY.")
    expected_key = access_key.encode("ascii")
    mcp_app = server.streamable_http_app(stateless_http=True, json_response=True)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await mcp_app(scope, receive, send)
            return

        authorization = [value for name, value in scope["headers"] if name == b"authorization"]
        if len(authorization) == 1:
            scheme, _, key = authorization[0].partition(b" ")
            if scheme.lower() == b"bearer" and compare_digest(key.lstrip(b" "), expected_key):
                await mcp_app(scope, receive, send)
                return

        response = JSONResponse(
            {"result": "unauthorized", "message": "A valid bureau access key is required."},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
        await response(scope, receive, send)

    return app
