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

ACCESS_KEY = "synthetic-bureau-http-test-key"
IDENTITY = {"nik": "0000000000000004", "full_name": "Contoh Tunggakan Berjalan"}
SLOW_IDENTITY = {"nik": "0000000000000006", "full_name": "Contoh Respons Lambat"}
HTTP_REFUSAL = {"result": "unauthorized", "message": "A valid bureau access key is required."}
LAUNCH = [sys.executable, "-m", "mcp_bureau", "--transport", "http", "--port", "0"]


@pytest.fixture(scope="module")
def bureau_http_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    log_path = tmp_path_factory.mktemp("bureau-http") / "stderr.log"
    with (
        log_path.open("w", encoding="utf-8") as stderr,
        subprocess.Popen(
            LAUNCH,
            env={**os.environ, "BUREAU_ACCESS_KEY": ACCESS_KEY},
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


def test_http_adapter_enforces_its_default_deadline_concurrently(bureau_http_url: str) -> None:
    async def exercise() -> None:
        async with BureauClient.http(bureau_http_url, ACCESS_KEY) as bureau:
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
            finally:
                if not slow_call.done():
                    slow_call.cancel()
                    await asyncio.gather(slow_call, return_exceptions=True)

    asyncio.run(exercise())
