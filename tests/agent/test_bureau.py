"""The MCP client adapter against an in-memory MCP server."""

import asyncio
import sys
import time
from typing import Any

import pytest
from mcp import StdioServerParameters
from mcp.server import MCPServer

from app.agent.bureau import (
    BUREAU_TOOLS,
    ActiveLoans,
    BureauAnswer,
    CreditReport,
    Person,
    connect_bureau,
)
from tests.agent.fakes import FakeBureau, failure, loans, report

PERSON = Person(nik="0012345678901234", full_name="Budi Contoh")


def ask(target: Any, *names: str, timeout: float = 5) -> list[BureauAnswer]:
    async def run() -> list[BureauAnswer]:
        async with connect_bureau(target, timeout) as bureau:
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
    assert credit.facts.credit_score == 640
    assert credit.facts.worst_days_past_due_24_months == 45
    assert isinstance(active.facts, ActiveLoans)
    assert active.facts.total_monthly_installments == 1_000_000
    assert [loan.lender for loan in active.facts.loans] == ["Bank Contoh 1", "Bank Contoh 2"]


def test_a_thin_file_has_no_score() -> None:
    (answer,) = ask(FakeBureau(credit=report(thin=True)).server(), "get_credit_report")
    assert answer.ok
    assert answer.facts.credit_score is None


def test_an_identity_mismatch_is_an_answer_only_for_the_identity_check() -> None:
    mismatch = failure("identity_mismatch")
    bureau = FakeBureau(identity=mismatch, credit=mismatch, active=mismatch)
    answers = ask(bureau.server(), *BUREAU_TOOLS)
    assert [answer.ok for answer in answers] == [True, False, False]
    assert {answer.result for answer in answers} == {"identity_mismatch"}


@pytest.mark.parametrize(
    "result", ["not_found", "invalid_request", "unauthorized", "temporarily_unavailable"]
)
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
        {"result": "found", "report": {**report()["report"], "credit_score": 851}},
        {"result": "found", "report": {**report()["report"], "credit_score": "720"}},
    ],
)
def test_an_answer_in_the_wrong_shape_is_a_failure(content: dict) -> None:
    (answer,) = ask(FakeBureau(credit=content or {"other": 1}).server(), "get_credit_report")
    assert answer == BureauAnswer("invalid_answer", ok=False)


def test_a_slow_answer_is_a_timeout_and_the_next_call_works() -> None:
    bureau = FakeBureau(identity=[30.0, {"result": "match"}])
    started = time.perf_counter()
    first, second = ask(bureau.server(), "verify_identity", "verify_identity", timeout=0.3)
    assert first == BureauAnswer("timeout", ok=False)
    assert second.result == "match"
    assert time.perf_counter() - started < 5


def test_a_tool_that_raises_is_unavailable() -> None:
    server = MCPServer("broken")

    @server.tool()
    def verify_identity(nik: str, full_name: str) -> dict[str, Any]:
        raise RuntimeError("broken")

    assert ask(server, "verify_identity") == [BureauAnswer("temporarily_unavailable", ok=False)]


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
        async with connect_bureau(target, 5) as bureau:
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
