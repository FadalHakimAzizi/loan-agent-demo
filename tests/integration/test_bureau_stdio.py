"""Exercise the bureau subprocess and lending adapter over MCP stdio."""

import asyncio
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from mcp import Client, types
from mcp.server import Server, ServerRequestContext

from app.agent.bureau_client import BureauClient, BureauInvalidResponse
from mcp_bureau.models import ActiveLoansFound, CreditReportFound, IdentityMatch

TOOLS = ["verify_identity", "get_credit_report", "list_active_loans"]
IDENTITY = {"nik": "0000000000000004", "full_name": "Contoh Tunggakan Berjalan"}


def _audit_events(stderr: str) -> list[dict[str, object]]:
    entries = [json.loads(line) for line in stderr.split("\n")[:-1] if line.startswith("{")]
    return [entry for entry in entries if entry.get("event") == "bureau_request"]


def test_stdio_adapter_discovers_and_calls_all_three_tools() -> None:
    async def exercise() -> None:
        async with BureauClient.stdio() as bureau:
            tools = await bureau.list_tools()
            assert [tool.name for tool in tools] == TOOLS
            for tool in tools:
                assert tool.description
                assert set(tool.input_schema["required"]) == {"nik", "full_name"}
                assert tool.input_schema["additionalProperties"] is False
                assert tool.output_schema is not None
                assert tool.output_schema["type"] == "object"

            identity = await bureau.verify_identity(IDENTITY)
            assert isinstance(identity, IdentityMatch)
            report = await bureau.get_credit_report(IDENTITY)
            assert isinstance(report, CreditReportFound)
            assert report.data.score == 610
            loans = await bureau.list_active_loans(IDENTITY)
            assert isinstance(loans, ActiveLoansFound)
            assert loans.data.total_monthly_installments_rp == 500_000
            assert loans.data.max_current_days_overdue == 45

    asyncio.run(exercise())


def test_stdio_adapter_receives_typed_invalid_arguments_and_recovers() -> None:
    async def exercise() -> None:
        async with BureauClient.stdio() as bureau:
            invalid = await bureau.get_credit_report({"nik": IDENTITY["nik"]})
            assert invalid.model_dump() == {
                "result": "invalid_request",
                "message": "A full name with text is required.",
            }
            assert isinstance(await bureau.get_credit_report(IDENTITY), CreditReportFound)

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("structured", "advertise_schema"),
    [(None, True), ({"result": "found", "message": "Unexpected success kind."}, False)],
    ids=["missing-structured-reply", "unexpected-structured-reply"],
)
def test_adapter_rejects_malformed_structured_replies(
    structured: dict[str, str] | None, advertise_schema: bool
) -> None:
    async def list_tools(
        ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name="verify_identity",
                    input_schema={"type": "object"},
                    output_schema={"type": "object"} if advertise_schema else None,
                )
            ]
        )

    async def call_tool(
        ctx: ServerRequestContext, params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        content = [types.TextContent(type="text", text="Synthetic test reply")]
        if structured is None:
            return types.CallToolResult(content=content)
        return types.CallToolResult(content=content, structured_content=structured)

    async def exercise() -> None:
        server = Server("invalid-reply-test", on_list_tools=list_tools, on_call_tool=call_tool)
        async with Client(server) as client:
            with pytest.raises(BureauInvalidResponse, match="invalid response"):
                await BureauClient(client).verify_identity(IDENTITY)

    asyncio.run(exercise())


def test_default_launcher_reserves_stdout_for_protocol_frames() -> None:
    async def exercise() -> None:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "mcp_bureau",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        assert process.stdin is not None and process.stdout is not None
        initialize = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "stdio-test", "version": "1"},
            },
        }
        try:
            process.stdin.write(json.dumps(initialize).encode("utf-8") + b"\n")
            await process.stdin.drain()
            first_frame = json.loads(await asyncio.wait_for(process.stdout.readline(), timeout=15))
            assert first_frame["jsonrpc"] == "2.0"
            assert first_frame["id"] == 1
            assert "result" in first_frame
            remaining, _ = await asyncio.wait_for(process.communicate(), timeout=10)
            assert remaining == b""
            assert process.returncode == 0
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()

    asyncio.run(exercise())


def test_stdio_audits_each_lookup_and_cancellation_without_identifiers(tmp_path: Path) -> None:
    log_path = tmp_path / "stderr.log"
    unknown = {"nik": "0000000000000999", "full_name": "Contoh NIK Tanpa Rekam"}
    malformed = {"nik": "00-synthetic-invalid", "full_name": "Contoh NIK Keliru"}
    mismatch = {"nik": IDENTITY["nik"], "full_name": "Contoh Nama Berbeda"}
    slow = {"nik": "0000000000000006", "full_name": "Contoh Respons Lambat"}

    async def exercise() -> None:
        with log_path.open("w", encoding="utf-8") as stderr:
            async with BureauClient.stdio(stderr=stderr) as bureau:
                await bureau.list_tools()
                assert _audit_events(log_path.read_text(encoding="utf-8")) == []

                assert (await bureau.verify_identity(IDENTITY)).result == "match"
                assert (await bureau.get_credit_report(unknown)).result == "not_found"
                assert (
                    await bureau.get_credit_report({"nik": IDENTITY["nik"]})
                ).result == "invalid_request"
                assert (await bureau.verify_identity(malformed)).result == "invalid_request"
                assert (await bureau.list_active_loans(mismatch)).result == "identity_mismatch"
                assert (
                    await bureau.verify_identity({"full_name": IDENTITY["full_name"]})
                ).result == "invalid_request"

                with pytest.raises(TimeoutError):
                    async with asyncio.timeout(1):
                        await bureau.verify_identity(slow)

                async with asyncio.timeout(4):
                    while len(_audit_events(log_path.read_text(encoding="utf-8"))) < 7:
                        await asyncio.sleep(0.02)

    asyncio.run(exercise())

    stderr = log_path.read_text(encoding="utf-8")
    events = _audit_events(stderr)
    assert [(event["capability"], event["masked_nik"], event["result"]) for event in events] == [
        ("verify_identity", "0004", "match"),
        ("get_credit_report", "0999", "not_found"),
        ("get_credit_report", "0004", "invalid_request"),
        ("verify_identity", None, "invalid_request"),
        ("list_active_loans", "0004", "identity_mismatch"),
        ("verify_identity", None, "invalid_request"),
        ("verify_identity", "0006", "cancelled"),
    ]
    for event in events:
        assert set(event) == {
            "event",
            "capability",
            "masked_nik",
            "result",
            "timestamp",
            "duration_ms",
        }
        assert datetime.fromisoformat(event["timestamp"]).utcoffset() == timedelta(0)
        assert type(event["duration_ms"]) is int and event["duration_ms"] >= 0

    for applicant in (IDENTITY, unknown, malformed, mismatch, slow):
        assert all(value not in stderr for value in applicant.values())
