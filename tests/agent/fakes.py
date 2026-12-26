"""Stand-ins for the AI service and the credit bureau.

ScriptedAi answers with a prepared list, across both attempts. FakeBureau is a real MCP server in
memory, so the tests go through our real MCP client adapter.
"""

import asyncio
import copy
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from itertools import count
from typing import Any

from mcp import Client
from mcp.server import MCPServer

from app.agent.ai_client import AiReply, InjectionAnswer, TokenUsage, ToolCall
from app.agent.bureau import Bureau, connect_bureau
from app.agent.bureau_client import BureauClient
from app.settings import Settings

_call_ids = count(1)


def call(name: str, arguments: str = "{}", *, reasoning: str | None = None) -> AiReply:
    """An answer in which the AI calls one tool."""
    return AiReply(
        finish_reason="tool_calls",
        reasoning=reasoning,
        tool_calls=[ToolCall(f"call-{next(_call_ids)}", name, arguments)],
        usage=TokenUsage(input=100, cached_input=40, output=10),
    )


def submit(decision: str, text: str = "Pemeriksaan kebijakan selesai.", cites=("R3",)) -> AiReply:
    reasons = [{"text": text, "cites": list(cites)}]
    return call("submit_recommendation", json.dumps({"decision": decision, "reasons": reasons}))


def gather_facts() -> list[AiReply]:
    """The five tool calls of a normal review, in the order the instructions ask for."""
    return [
        call("verify_identity"),
        call("get_credit_report"),
        call("list_active_loans"),
        call("calculate_installment"),
        call("evaluate_policy"),
    ]


type Scripted = AiReply | Exception | Callable[[], Awaitable[AiReply]]
type ScriptedCheck = InjectionAnswer | Exception | Callable[[], Awaitable[InjectionAnswer]]

CHECK_USAGE = TokenUsage(input=300, cached_input=200, output=20)
NO_SIGN = InjectionAnswer(False, "Hanya tujuan pinjaman.", CHECK_USAGE)
POSSIBLE_INJECTION = InjectionAnswer(True, "Teks memberi perintah.", CHECK_USAGE)


class ScriptedAi:
    def __init__(self, *script: Scripted, injection: ScriptedCheck = NO_SIGN) -> None:
        self._script = list(script)
        self._injection = injection
        self.checked: list[str] = []
        self.requests: list[list[dict[str, Any]]] = []
        self.tools: list[dict[str, Any]] = []

    async def complete(self, messages: list[dict], tools: list[dict]) -> AiReply:
        self.requests.append(copy.deepcopy(messages))
        self.tools = tools
        assert self._script, "The AI was called more often than the script expects."
        answer = self._script.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, AiReply) else await answer()

    async def check_injection(self, purpose: str) -> InjectionAnswer:
        self.checked.append(purpose)
        answer = self._injection
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, InjectionAnswer) else await answer()

    @property
    def unused(self) -> int:
        return len(self._script)

    @asynccontextmanager
    async def open(self, _settings: Settings) -> AsyncIterator["ScriptedAi"]:
        yield self


async def never_answers() -> AiReply:
    await asyncio.sleep(60)
    raise AssertionError("The time limit should have cancelled this call.")


def report(score: int | None = 720, *, thin: bool = False, worst_days: int = 0) -> dict[str, Any]:
    return {
        "result": "found",
        "message": "Credit report found.",
        "data": {
            "thin_file": thin,
            "score": None if thin else score,
            "file_age_months": 0 if thin else 48,
            "late_payments_24m": 1 if worst_days else 0,
            "worst_delinquency_days_24m": worst_days,
            "report_date": "2026-11-01",
        },
    }


def loans(*installments: int, days_overdue: int = 0) -> dict[str, Any]:
    """Active loans; the overdue days belong to the first one."""
    items = [
        {
            "lender": f"Bank Contoh {number}",
            "outstanding_balance_rp": installment * 10,
            "monthly_installment_rp": installment,
            "status": "overdue" if days_overdue and number == 1 else "current",
            "current_days_overdue": days_overdue if number == 1 else 0,
        }
        for number, installment in enumerate(installments, start=1)
    ]
    return {
        "result": "found",
        "message": "Active loan lookup completed.",
        "data": {
            "loans": items,
            "total_monthly_installments_rp": sum(installments),
            "max_current_days_overdue": days_overdue,
        },
    }


def failure(result: str) -> dict[str, Any]:
    return {"result": result, "message": "Contoh pesan."}


MATCH = {"result": "match", "message": "Identity matched."}
UNAVAILABLE = failure("temporarily_unavailable")
type Answer = dict[str, Any] | float


class FakeBureau:
    """Answers per tool, one after the other; the last one repeats. A number is a delay."""

    def __init__(
        self,
        identity: Answer | list[Answer] | None = None,
        credit: Answer | list[Answer] | None = None,
        active: Answer | list[Answer] | None = None,
    ) -> None:
        self._answers = {
            "verify_identity": _as_list(identity or MATCH),
            "get_credit_report": _as_list(credit or report()),
            "list_active_loans": _as_list(active or loans(500_000)),
        }
        self.calls: list[tuple[str, str, str]] = []

    def server(self) -> MCPServer:
        server = MCPServer("fake bureau")
        for name in self._answers:
            server.add_tool(self._tool(name), name=name, description=f"Bureau tool {name}.")
        return server

    def _tool(self, name: str) -> Callable[..., Awaitable[dict[str, Any]]]:
        async def answer(nik: str, full_name: str) -> dict[str, Any]:
            self.calls.append((name, nik, full_name))
            answers = self._answers[name]
            current = answers.pop(0) if len(answers) > 1 else answers[0]
            if isinstance(current, (int, float)):
                await asyncio.sleep(current)
                return failure("temporarily_unavailable")
            return current

        return answer

    @asynccontextmanager
    async def open(self, settings: Settings) -> AsyncIterator[Bureau]:
        timeout = settings.bureau_timeout_seconds
        async with connect_bureau(client_for(self.server(), timeout), timeout) as bureau:
            yield bureau


def client_for(target: Any, timeout: float) -> AbstractAsyncContextManager[BureauClient]:
    """The real client of feature 002, connected to a server in memory or to any transport."""
    return BureauClient._connect(Client(target, read_timeout_seconds=timeout), timeout)


def _as_list(value: Answer | list[Answer]) -> list[Answer]:
    return list(value) if isinstance(value, list) else [value]
