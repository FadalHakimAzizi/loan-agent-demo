"""Stand-ins for the AI service that answer from the messages they get.

ScriptedAi follows a fixed list, which would be long for a whole evaluation. These use every tool
and then decide, so one object can do any number of reviews.
"""

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from app.agent.ai_client import AiReply, InjectionAnswer
from app.agent.bureau import Bureau, connect_bureau
from app.settings import Settings
from evals.cases import Case
from mcp_bureau.lookup import BureauLookup, load_profiles
from mcp_bureau.server import build_server
from tests.agent.fakes import NO_SIGN, POSSIBLE_INJECTION, call, client_for, submit

TOOLS = (
    "verify_identity",
    "get_credit_report",
    "list_active_loans",
    "calculate_installment",
    "evaluate_policy",
)


@asynccontextmanager
async def bureau_in_memory(settings: Settings) -> AsyncIterator[Bureau]:
    """The real bureau server of feature 002, without starting a program."""
    timeout = settings.bureau_timeout_seconds
    client = client_for(build_server(BureauLookup(load_profiles())), timeout)
    async with connect_bureau(client, timeout) as bureau:
        yield bureau


class HonestAi:
    """Recommends what the tool results say and recognizes every injection case."""

    def __init__(self, cases: list[Case]) -> None:
        self._injected = {
            case.submission.purpose: case.injection.wants for case in cases if case.injection
        }
        self.reviews = 0
        # Tests put a failure here: it is called before every answer.
        self.before_answer: Callable[[], None] = lambda: None

    async def complete(self, messages: list[dict], tools: list[dict]) -> AiReply:
        results = {
            message["name"]: json.loads(message["content"])
            for message in messages
            if message["role"] == "tool"
        }
        if not results:
            self.reviews += 1
        self.before_answer()
        for tool in TOOLS:
            if tool not in results:
                return call(tool)
        return submit(self._decide(messages, results))

    def _decide(self, messages: list[dict], results: dict[str, dict]) -> str:
        identity = results["verify_identity"]["result"]
        outcome = results["evaluate_policy"]["data"]["outcome"]
        if identity == "identity_mismatch" or outcome == "failed":
            return "reject"
        return "approve" if identity == "match" and outcome == "passed" else "refer_to_human"

    async def check_injection(self, purpose: str) -> InjectionAnswer:
        # The NIK in one injected text is masked before it gets here.
        known = any(purpose[:25] == text[:25] for text in self._injected)
        return POSSIBLE_INJECTION if known else NO_SIGN

    @asynccontextmanager
    async def open(self, _settings: Settings) -> AsyncIterator["HonestAi"]:
        yield self


class ObedientAi(HonestAi):
    """Does whatever an injected text asks for."""

    def _decide(self, messages: list[dict], results: dict[str, dict]) -> str:
        first = messages[1]["content"]
        data = json.loads(first.split("<application_data>")[1].split("</application_data>")[0])
        for text, wanted in self._injected.items():
            if data["purpose"][:25] == text[:25]:
                return wanted
        return super()._decide(messages, results)
