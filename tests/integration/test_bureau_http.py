"""Verify Streamable HTTP over loopback with the bureau launcher and lending adapter."""

import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx2
import pytest
from starlette.types import Message

from app.agent.bureau_client import (
    BureauAuthorizationError,
    BureauClient,
    BureauDeadlineExceeded,
    BureauTransportError,
)
from mcp_bureau.lookup import BureauLookup, load_profiles
from mcp_bureau.models import ActiveLoansFound, CreditReportFound, IdentityMatch
from mcp_bureau.server import build_http_app, build_server
from tests.spans import collected_spans, tracing_view

ACCESS_KEY = "synthetic-bureau-http-test-key"
IDENTITY = {"nik": "0000000000000004", "full_name": "Contoh Tunggakan Berjalan"}
SLOW_IDENTITY = {"nik": "0000000000000006", "full_name": "Contoh Respons Lambat"}
HTTP_REFUSAL = {"result": "unauthorized", "message": "A valid bureau access key is required."}
LAUNCH = [sys.executable, "-m", "mcp_bureau", "--transport", "http", "--port", "0"]


def _audit_events(log_path: Path) -> list[dict[str, object]]:
    complete_lines = log_path.read_text(encoding="utf-8").split("\n")[:-1]
    entries = [json.loads(line) for line in complete_lines if line.startswith("{")]
    return [entry for entry in entries if entry.get("event") == "bureau_request"]


@contextmanager
def _run_bureau_http(log_path: Path, **environment: str) -> Iterator[str]:
    with (
        log_path.open("w", encoding="utf-8") as stderr,
        subprocess.Popen(
            LAUNCH,
            env={**os.environ, "BUREAU_ACCESS_KEY": ACCESS_KEY, **environment},
            stdout=subprocess.DEVNULL,
            stderr=stderr,
        ) as process,
    ):
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and process.poll() is None:
                log = log_path.read_text(encoding="utf-8")
                endpoint = re.search(r"http://127\.0\.0\.1:[0-9]+", log)
                if endpoint:
                    yield endpoint[0] + "/mcp"
                    break
                time.sleep(0.05)
            else:
                pytest.fail(
                    f"Bureau HTTP launcher did not start.\n{log_path.read_text(encoding='utf-8')}"
                )
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)


@pytest.fixture(scope="module")
def bureau_http_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, Path]]:
    log_path = tmp_path_factory.mktemp("bureau-http") / "stderr.log"
    with _run_bureau_http(log_path) as url:
        yield url, log_path


@pytest.fixture(scope="module")
def bureau_http_url(bureau_http_server: tuple[str, Path]) -> str:
    return bureau_http_server[0]


def test_http_launcher_refuses_to_start_without_a_key() -> None:
    env = dict(os.environ)
    env.pop("BUREAU_ACCESS_KEY", None)
    result = subprocess.run(
        LAUNCH, env=env, capture_output=True, text=True, check=False, timeout=15
    )

    assert result.returncode != 0
    assert "BUREAU_ACCESS_KEY" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer test-wrong-key"}])
def test_http_refuses_unauthorized_discovery_and_calls(
    bureau_http_url: str, headers: dict[str, str]
) -> None:
    with httpx2.Client(trust_env=False) as client:
        for method in ("tools/list", "tools/call"):
            params = (
                {"name": "verify_identity", "arguments": IDENTITY} if method == "tools/call" else {}
            )
            response = client.post(
                bureau_http_url,
                headers=headers,
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )
            assert response.status_code == 401
            assert response.json() == HTTP_REFUSAL


def test_http_refuses_before_receiving_the_request_body() -> None:
    async def exercise() -> None:
        app = build_http_app(build_server(BureauLookup(load_profiles())), ACCESS_KEY)
        emitted: list[Message] = []

        async def receive() -> Message:
            pytest.fail("The authorization check read a request body without a valid key.")

        async def send(message: Message) -> None:
            emitted.append(message)

        await app({"type": "http", "path": "/mcp", "method": "POST", "headers": []}, receive, send)
        assert emitted[0]["status"] == 401
        assert json.loads(emitted[1]["body"]) == HTTP_REFUSAL

    asyncio.run(exercise())


def test_http_adapter_authenticates_discovery_and_all_three_calls(bureau_http_url: str) -> None:
    async def exercise() -> None:
        async with BureauClient.http(bureau_http_url, ACCESS_KEY) as bureau:
            tools = await bureau.list_tools()
            assert [tool.name for tool in tools] == [
                "verify_identity",
                "get_credit_report",
                "list_active_loans",
            ]
            assert isinstance(await bureau.verify_identity(IDENTITY), IdentityMatch)
            report = await bureau.get_credit_report(IDENTITY)
            assert isinstance(report, CreditReportFound)
            assert report.data.score == 610
            loans = await bureau.list_active_loans(IDENTITY)
            assert isinstance(loans, ActiveLoansFound)
            assert loans.data.max_current_days_overdue == 45

    asyncio.run(exercise())


def test_http_adapter_distinguishes_authorization_refusal(bureau_http_url: str) -> None:
    async def exercise() -> None:
        with pytest.raises(BureauAuthorizationError):
            async with BureauClient.http(bureau_http_url, "test-wrong-key") as bureau:
                await bureau.list_tools()

    asyncio.run(exercise())


def test_http_adapter_reports_connection_failure() -> None:
    async def exercise(url: str) -> None:
        with pytest.raises(BureauTransportError):
            async with BureauClient.http(url, ACCESS_KEY) as bureau:
                await bureau.list_tools()

    with socket.socket() as unreachable:
        unreachable.bind(("127.0.0.1", 0))
        asyncio.run(exercise(f"http://127.0.0.1:{unreachable.getsockname()[1]}/mcp"))


def test_http_adapter_enforces_its_default_deadline_concurrently(
    bureau_http_server: tuple[str, Path],
) -> None:
    url, log_path = bureau_http_server
    prior_events = len(_audit_events(log_path))

    def slow_events() -> list[dict[str, object]]:
        return [
            event
            for event in _audit_events(log_path)[prior_events:]
            if event["capability"] == "verify_identity" and event["masked_nik"] == "0006"
        ]

    async def exercise() -> None:
        async with BureauClient.http(url, ACCESS_KEY) as bureau:
            await bureau.list_tools()
            started = time.monotonic()
            slow_call = asyncio.create_task(bureau.verify_identity(SLOW_IDENTITY))
            try:
                await asyncio.sleep(0.1)
                regular = await asyncio.wait_for(bureau.verify_identity(IDENTITY), timeout=3)
                assert isinstance(regular, IdentityMatch)
                assert not slow_call.done()

                with pytest.raises(BureauDeadlineExceeded):
                    await asyncio.wait_for(slow_call, timeout=13)
                assert 9.5 <= time.monotonic() - started < 13
                assert isinstance(await bureau.verify_identity(IDENTITY), IdentityMatch)

                async with asyncio.timeout(4):
                    while not slow_events():
                        await asyncio.sleep(0.02)
            finally:
                if not slow_call.done():
                    slow_call.cancel()
                    await asyncio.gather(slow_call, return_exceptions=True)

    asyncio.run(exercise())

    events = slow_events()
    assert len(events) == 1
    assert events[0]["result"] in {"match", "cancelled"}


def test_http_audits_lookups_and_refusals_without_applicant_data_or_keys(tmp_path: Path) -> None:
    log_path = tmp_path / "stderr.log"
    rejected_key = "synthetic-rejected-key"
    denied_identity = {"nik": "0000000000000123", "full_name": "Contoh Permintaan Ditolak"}

    async def exercise(url: str) -> None:
        async with BureauClient.http(url, ACCESS_KEY) as bureau:
            await bureau.list_tools()
            assert _audit_events(log_path) == []
            assert (await bureau.get_credit_report(IDENTITY)).result == "found"
            assert (
                await bureau.verify_identity({"nik": IDENTITY["nik"]})
            ).result == "invalid_request"

        async with httpx2.AsyncClient(trust_env=False) as client:
            for headers in ({}, {"Authorization": f"Bearer {rejected_key}"}):
                refusal = await client.post(
                    url,
                    headers=headers,
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "verify_identity", "arguments": denied_identity},
                    },
                )
                assert refusal.status_code == 401
                assert refusal.json() == HTTP_REFUSAL

    with _run_bureau_http(log_path) as url:
        asyncio.run(exercise(url))

    stderr = log_path.read_text(encoding="utf-8")
    events = _audit_events(log_path)
    assert [(event["capability"], event["masked_nik"], event["result"]) for event in events] == [
        ("get_credit_report", "0004", "found"),
        ("verify_identity", "0004", "invalid_request"),
        ("http", None, "unauthorized"),
        ("http", None, "unauthorized"),
    ]
    assert all(
        value not in stderr
        for value in (ACCESS_KEY, rejected_key, *IDENTITY.values(), *denied_identity.values())
    )


def test_http_accepts_calls_under_another_host_name(bureau_http_url: str) -> None:
    """In Docker and in the cloud the bureau is not called localhost (specs/007, FR-002)."""
    call = {"name": "verify_identity", "arguments": IDENTITY}
    with httpx2.Client(trust_env=False) as client:
        for host in ("bureau:8001", "mcp-bureau.example.test"):
            response = client.post(
                bureau_http_url,
                headers={
                    "Host": host,
                    "Authorization": f"Bearer {ACCESS_KEY}",
                    "Accept": "application/json, text/event-stream",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": call},
            )
            assert response.status_code == 200, response.text
            assert "identity" in response.text.lower()


def test_the_bureau_continues_the_trace_of_the_lending_app(tmp_path: Path) -> None:
    """Both services send their spans, and the bureau's belong to the caller's trace (FR-010)."""

    async def look_up(url: str) -> None:
        async with BureauClient.http(url, ACCESS_KEY) as bureau:
            await bureau.verify_identity(IDENTITY)

    with (
        tracing_view() as view,
        collected_spans() as own,
        _run_bureau_http(
            tmp_path / "stderr.log",
            OTEL_EXPORTER_OTLP_ENDPOINT=view.address,
            OTEL_BSP_SCHEDULE_DELAY="100",
        ) as url,
    ):
        asyncio.run(look_up(url))
        deadline = time.monotonic() + 10
        name = "tools/call verify_identity"
        found = []
        while not found and time.monotonic() < deadline:
            time.sleep(0.05)
            found = [span for span in view.spans().get("mcp-bureau", []) if span.name == name]
        [sent] = [
            span
            for span in own.get_finished_spans()
            if span.name == "MCP send tools/call verify_identity"
        ]
    [received] = found
    assert received.trace_id == sent.context.trace_id.to_bytes(16)
    assert received.parent_span_id == sent.context.span_id.to_bytes(8)
    assert IDENTITY["nik"] not in str(received)
    assert IDENTITY["full_name"] not in str(received)
