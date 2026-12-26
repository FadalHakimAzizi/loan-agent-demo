"""The MCP client adapter against an in-memory MCP server."""

import asyncio
import sys
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
import uvicorn
from mcp import StdioServerParameters
from mcp.server import MCPServer
from pydantic import SecretStr

from app.agent.bureau import (
    BUREAU_TOOLS,
    BureauAnswer,
    Person,
    connect_bureau,
    open_bureau,
)
from app.settings import Settings, get_settings
from mcp_bureau.lookup import BureauLookup, load_profiles
from mcp_bureau.models import ActiveLoanList, CreditReport
from mcp_bureau.server import build_http_app, build_server
from tests.agent.fakes import MATCH, FakeBureau, client_for, failure, loans, report

PERSON = Person(nik="0012345678901234", full_name="Budi Contoh")


def ask(target: Any, *names: str, timeout: float = 5) -> list[BureauAnswer]:
    async def run() -> list[BureauAnswer]:
        async with connect_bureau(client_for(target, timeout), timeout) as bureau:
            return [await bureau.call(name, PERSON) for name in names]

    return asyncio.run(run())


def test_the_system_supplies_the_person() -> None:
    bureau = FakeBureau()
    ask(bureau.server(), "verify_identity")
    assert bureau.calls == [("verify_identity", PERSON.nik, PERSON.full_name)]


def test_successful_answers_become_facts() -> None:
    bureau = FakeBureau(credit=report(640, worst_days=45), active=loans(700_000, 300_000))
    identity, credit, active = ask(bureau.server(), *BUREAU_TOOLS)
    assert (identity.result, identity.ok, identity.facts) == ("match", True, None)
    assert isinstance(credit.facts, CreditReport)
    assert credit.facts.score == 640
    assert credit.facts.worst_delinquency_days_24m == 45
    assert isinstance(active.facts, ActiveLoanList)
    assert active.facts.total_monthly_installments_rp == 1_000_000
    assert [loan.lender for loan in active.facts.loans] == ["Bank Contoh 1", "Bank Contoh 2"]


def test_a_thin_file_has_no_score() -> None:
    (answer,) = ask(FakeBureau(credit=report(thin=True)).server(), "get_credit_report")
    assert answer.ok
    assert answer.facts.score is None


def test_an_identity_mismatch_is_an_answer_only_for_the_identity_check() -> None:
    mismatch = failure("identity_mismatch")
    bureau = FakeBureau(identity=mismatch, credit=mismatch, active=mismatch)
    answers = ask(bureau.server(), *BUREAU_TOOLS)
    assert [answer.ok for answer in answers] == [True, False, False]
    assert {answer.result for answer in answers} == {"identity_mismatch"}


@pytest.mark.parametrize("result", ["not_found", "invalid_request", "temporarily_unavailable"])
def test_other_results_are_failures(result: str) -> None:
    bureau = FakeBureau(identity=failure(result), credit=failure(result), active=failure(result))
    assert ask(bureau.server(), *BUREAU_TOOLS) == [BureauAnswer(result, ok=False)] * 3


@pytest.mark.parametrize(
    "content",
    [
        {},
        {"result": "excellent"},
        {"result": "match"},
        {"result": "found"},
        {**report(), "data": {**report()["data"], "score": 851}},
        {**report(), "data": {**report()["data"], "score": "720"}},
    ],
)
def test_an_answer_in_the_wrong_shape_is_a_failure(content: dict) -> None:
    (answer,) = ask(FakeBureau(credit=content or {"other": 1}).server(), "get_credit_report")
    assert answer == BureauAnswer("invalid_answer", ok=False)


def test_a_slow_answer_is_a_timeout_and_the_next_call_works() -> None:
    bureau = FakeBureau(identity=[30.0, MATCH])
    started = time.perf_counter()
    first, second = ask(bureau.server(), "verify_identity", "verify_identity", timeout=0.3)
    assert first == BureauAnswer("timeout", ok=False)
    assert second.result == "match"
    assert time.perf_counter() - started < 5


def test_a_tool_that_raises_gives_no_usable_answer() -> None:
    server = MCPServer("broken")

    @server.tool()
    def verify_identity(nik: str, full_name: str) -> dict[str, Any]:
        raise RuntimeError("broken")

    assert ask(server, "verify_identity") == [BureauAnswer("invalid_answer", ok=False)]


@pytest.mark.parametrize(
    "target",
    [
        StdioServerParameters(command="a-program-that-does-not-exist", args=[]),
        StdioServerParameters(command=sys.executable, args=["-c", "raise SystemExit(1)"]),
        "http://127.0.0.1:9/mcp",
    ],
    ids=["no program", "program stops", "nothing listens"],
)
def test_a_bureau_that_cannot_be_reached_makes_its_tools_fail(target: Any) -> None:
    answers = ask(target, *BUREAU_TOOLS)
    assert answers == [BureauAnswer("temporarily_unavailable", ok=False)] * 3


def test_a_missing_tool_is_unavailable() -> None:
    assert ask(MCPServer("empty"), "verify_identity") == [
        BureauAnswer("temporarily_unavailable", ok=False)
    ]


def definitions(target: Any) -> dict[str, dict]:
    async def run() -> list[dict]:
        async with connect_bureau(client_for(target, 5), 5) as bureau:
            return bureau.definitions()

    return {item["function"]["name"]: item["function"] for item in asyncio.run(run())}


def test_mcp_tools_become_function_tools_without_input() -> None:
    server = FakeBureau().server()
    server.add_tool(lambda: "x", name="delete_everything", description="Not for the AI.")
    converted = definitions(server)
    assert list(converted) == list(BUREAU_TOOLS)
    for name, function in converted.items():
        assert function["description"] == f"Bureau tool {name}."
        assert function["parameters"] == {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        }


def test_the_same_tools_exist_when_the_bureau_is_away() -> None:
    away = definitions(StdioServerParameters(command="a-program-that-does-not-exist", args=[]))
    assert {name: function["description"] for name, function in away.items()} == BUREAU_TOOLS


KNOWN = Person(nik="0000000000000004", full_name="Contoh Tunggakan Berjalan")
KEY = "test-only-bureau-key"


@pytest.fixture
def http_bureau() -> Iterator[tuple[str, Callable[[], None]]]:
    """The real bureau over HTTP on a free port: its URL and a function that stops it."""
    app = build_http_app(build_server(BureauLookup(load_profiles())), KEY)
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_config=None, lifespan="on"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.02)

    def stop() -> None:
        server.should_exit = server.force_exit = True
        thread.join(timeout=10)

    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}/mcp", stop
    stop()


def bureau_settings(url: str | None, key: str = KEY) -> Settings:
    return get_settings().model_copy(
        update={"bureau_url": url, "bureau_access_key": SecretStr(key)}
    )


def test_the_real_bureau_over_http_and_after_a_lost_connection(
    http_bureau: tuple[str, Callable[[], None]],
) -> None:
    url, stop = http_bureau

    async def run() -> list[BureauAnswer]:
        async with open_bureau(bureau_settings(url)) as bureau:
            answers = [await bureau.call(name, KNOWN) for name in BUREAU_TOOLS]
            await asyncio.to_thread(stop)
            answers.append(await bureau.call("verify_identity", KNOWN))
            await asyncio.sleep(0.1)  # The run goes on: only the call has failed.
            return answers

    identity, credit, active, lost = asyncio.run(run())
    assert identity == BureauAnswer("match", ok=True)
    assert credit.facts.score == 610
    assert active.facts.max_current_days_overdue == 45
    assert lost == BureauAnswer("temporarily_unavailable", ok=False)


def test_a_wrong_key_is_unauthorized(http_bureau: tuple[str, Callable[[], None]]) -> None:
    async def run() -> BureauAnswer:
        async with open_bureau(bureau_settings(http_bureau[0], "wrong-key")) as bureau:
            return await bureau.call("verify_identity", KNOWN)

    assert asyncio.run(run()) == BureauAnswer("unauthorized", ok=False)


def test_the_real_bureau_as_a_local_program() -> None:
    async def run() -> BureauAnswer:
        async with open_bureau(bureau_settings(None)) as bureau:
            return await bureau.call("list_active_loans", KNOWN)

    assert asyncio.run(run()).facts.total_monthly_installments_rp == 500_000
