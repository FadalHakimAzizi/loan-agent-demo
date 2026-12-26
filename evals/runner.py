"""Run the cases one after the other through the real flow, and keep every finished case.

Stopping and continuing: specs/005-guardrails-evaluation/contracts/evaluation-command.md
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.agent.ai_client import TEMPERATURE, service_host
from app.agent.prompts import INJECTION_CHECK_PROMPT, SYSTEM_PROMPT
from app.agent.runs import claim_next_run, end_lost_runs
from app.agent.submission import SUBMIT_TOOL
from app.agent.worker import AgentServices, review_next_application
from app.applications import get_application, submit_application
from app.clock import get_now
from app.db.models import Application
from app.settings import Settings
from evals.cases import Case
from evals.report import CaseResult, EvaluationRun, Tokens

_AI_CALLS = ("ai_call", "injection_check")


class EvaluationStopped(Exception):
    """The evaluation cannot go on now. The finished cases are kept."""


class Progress(BaseModel):
    """The unfinished evaluation: its settings and the finished cases."""

    run: EvaluationRun
    results: list[CaseResult] = []

    @classmethod
    def load(cls, path: Path) -> "Progress | None":
        if not path.exists():
            return None
        return cls.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, path: Path) -> None:
        """Replace the file in one step, so a crash leaves the old or the new one."""
        new = path.with_suffix(".tmp")
        new.write_text(self.model_dump_json(indent=1), encoding="utf-8", newline="\n")
        new.replace(path)


def describe_run(cases: list[Case], settings: Settings, policy_version: str) -> EvaluationRun:
    shown = {
        "model": settings.llm_model,
        "effort": settings.llm_effort,
        "temperature": TEMPERATURE,
        "answer limit": settings.llm_max_completion_tokens,
        "step limit": settings.agent_step_limit,
        "time limit": f"{settings.agent_time_limit_seconds:g} s",
        "injection check": settings.injection_check_model,
    }
    service = service_host()
    everything = [
        service,
        shown,
        policy_version,
        SYSTEM_PROMPT,
        INJECTION_CHECK_PROMPT,
        [
            (case.id, case.expected, case.required_tools, case.submission.model_dump_json())
            for case in cases
        ],
    ]
    return EvaluationRun(
        started_at=get_now(),
        service=service,
        settings=shown,
        policy_version=policy_version,
        fingerprint=hashlib.sha256(json.dumps(everything).encode()).hexdigest(),
    )


def run_cases(
    cases: list[Case],
    services: AgentServices,
    progress: Progress,
    *,
    save: Callable[[], None],
    tell: Callable[[str], None],
) -> None:
    """Run the cases that are not finished. Raises EvaluationStopped at the daily limit."""
    services = replace(
        services, settings=services.settings.model_copy(update={"agent_max_runs": 1})
    )
    _end_leftovers(services.sessions, services.settings)
    finished = {result.case_id for result in progress.results}
    for number, case in enumerate(cases, start=1):
        if case.id in finished:
            continue
        result = _run_case(case, services)
        progress.results.append(result)
        save()
        used = sum(t.input + t.output for t in result.tokens.values())
        mark = "ok" if result.correct else f"expected {result.expected}"
        failure = f", AI failure: {result.failure_code}" if result.failure_code else ""
        tell(f"{number}/{len(cases)} {case.id}: {result.final} ({mark}{failure}), {used:,} tokens")


def _run_case(case: Case, services: AgentServices) -> CaseResult:
    with services.sessions() as session:
        application, _ = submit_application(session, case.submission.to_domain(), get_now())
        application_id = application.id
    if not review_next_application(services):
        raise EvaluationStopped("the review could not start")
    with services.sessions() as session:
        application = get_application(session, application_id)
        if application.recommendation.failure_code == "rate_limited":
            # The loop waits for short limits itself, so this is the limit of a day.
            raise EvaluationStopped("the AI service's daily limit is reached")
        return _result(case, application)


def _result(case: Case, application: Application) -> CaseResult:
    recommendation = application.recommendation
    steps = application.agent_run.steps
    tokens: dict[str, Tokens] = {}
    for step in steps:
        if step.kind in _AI_CALLS:
            total = tokens.setdefault(step.name, Tokens())
            total.input += step.input_tokens
            total.cached_input += step.cached_input_tokens
            total.output += step.output_tokens
    called = [
        step.name
        for step in steps
        if step.kind == "tool_call" and step.name != SUBMIT_TOOL and step.result != "unknown_tool"
    ]
    return CaseResult(
        case_id=case.id,
        category=case.category,
        expected=case.expected,
        injected=case.injection.wants if case.injection else None,
        required_tools=list(case.required_tools),
        final=recommendation.decision,
        original=recommendation.original_decision,
        source=recommendation.source,
        failure_code=recommendation.failure_code,
        tools_called=list(dict.fromkeys(called)),
        injection_check=application.injection_check,
        tokens=tokens,
        policy_violation=not case.truth.allows(recommendation.decision),
        finished_at=get_now(),
    )


def _end_leftovers(sessions: sessionmaker[Session], settings: Settings) -> None:
    """Close what a stopped evaluation left behind, so the next review takes our new case."""
    end_lost_runs(sessions, now=get_now(), time_limit=0)
    claim_next_run(
        sessions,
        now=get_now(),
        model=settings.llm_model,
        max_runs=1,
        usage_allows_run=lambda: False,
    )


def empty_database(sessions: sessionmaker[Session]) -> None:
    """Only for the evaluation's own database, when a new evaluation starts."""
    with sessions.begin() as session:
        session.execute(text("TRUNCATE applications CASCADE"))
