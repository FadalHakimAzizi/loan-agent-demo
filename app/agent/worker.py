"""Review waiting applications in background threads, one thread per allowed run.

Each run has its own event loop in its own thread, so its database calls never block the web server.
"""

import asyncio
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import AbstractAsyncContextManager, contextmanager
from dataclasses import dataclass

from opentelemetry.trace import Span
from sqlalchemy.orm import Session, sessionmaker

from app.agent.ai_client import AiCallFailed, AiClient, InvalidToolCall, TokenUsage, open_groq
from app.agent.bureau import Bureau, open_bureau
from app.agent.loop import Failed, Submitted, recorded, run_attempt
from app.agent.prompts import first_messages
from app.agent.runs import (
    ClaimedRun,
    claim_next_run,
    end_lost_runs,
    finish_run,
    store_injection_check,
)
from app.agent.spans import mark_failed, span
from app.agent.tools import Toolbox
from app.agent.trace import RecordUsage, Step, Trace
from app.clock import get_now
from app.db.session import get_session_factory
from app.demo_reset import reset_demo_if_due
from app.domain.masking import Redactor
from app.domain.recommendation import InjectionFlag
from app.settings import Settings, get_settings
from app.usage import UsageUnknown, ai_budget

logger = logging.getLogger(__name__)

POLL_SECONDS = 1.0
MAX_ATTEMPTS = 2


def _always() -> bool:
    return True


def _count_nothing(_model: str, _usage: TokenUsage) -> None:
    pass


@dataclass(frozen=True)
class AgentServices:
    """What a run needs from outside. Tests replace the AI service and the bureau."""

    sessions: sessionmaker[Session]
    settings: Settings
    # None when no AI service key is configured.
    open_ai: Callable[[Settings], AbstractAsyncContextManager[AiClient]] | None
    open_bureau: Callable[[Settings], AbstractAsyncContextManager[Bureau]] = open_bureau
    # The daily AI budget (feature 007). The first one raises UsageUnknown when it cannot answer.
    usage_allows_run: Callable[[], bool] = _always
    record_usage: RecordUsage = _count_nothing


def services_from_settings() -> AgentServices:
    settings = get_settings()
    budget = ai_budget(settings)
    return AgentServices(
        sessions=get_session_factory(),
        settings=settings,
        open_ai=open_groq if settings.groq_api_key else None,
        usage_allows_run=budget.allows_run if budget else _always,
        record_usage=budget.record if budget else _count_nothing,
    )


def review_next_application(services: AgentServices) -> bool:
    """Review the application that has waited longest. Returns False when no run could start."""
    settings = services.settings
    end_lost_runs(services.sessions, now=get_now(), time_limit=settings.agent_time_limit_seconds)
    try:
        claimed = claim_next_run(
            services.sessions,
            now=get_now(),
            model=settings.llm_model,
            max_runs=settings.agent_max_runs,
            usage_allows_run=services.usage_allows_run,
        )
    except UsageUnknown as exc:
        logger.warning("No agent run starts, because the AI usage is not known: %s", exc)
        return False
    if claimed is None:
        return False
    with span(
        "agent_run", application_id=str(claimed.application_id), run_id=str(claimed.run_id)
    ) as run_span:
        try:
            outcome = asyncio.run(_review(services, claimed))
        except Exception:
            logger.exception("Agent run %s failed unexpectedly", claimed.run_id)
            outcome = Failed("internal_error")
        _describe(run_span, outcome)
        with span("final_check"):
            finish_run(services.sessions, claimed.run_id, outcome, get_now())
    logger.info("Agent run %s ended", claimed.run_id)
    return True


def _describe(current: Span, outcome: Submitted | Failed) -> None:
    failed = isinstance(outcome, Failed)
    current.set_attribute("loan.outcome", outcome.code if failed else "submitted")
    if failed:
        mark_failed(current, outcome.code)


async def _review(services: AgentServices, claimed: ClaimedRun) -> Submitted | Failed:
    """Check the purpose once, then up to two attempts; only a temporary problem gets the second
    one (FR-018). The result of the check is stored and not used here.
    """
    if services.open_ai is None:
        return Failed("ai_not_configured")
    clock = asyncio.get_running_loop().time
    limit = services.settings.agent_time_limit_seconds
    started = clock()
    redactor = Redactor(claimed.application.full_name)
    trace = Trace(services.sessions, claimed.run_id, redactor, services.record_usage)
    flag = await _check_injection(services, redactor.text(claimed.application.purpose), trace)
    store_injection_check(services.sessions, claimed.run_id, flag, get_now())
    for attempt in range(1, MAX_ATTEMPTS + 1):
        trace.attempt = attempt
        # The check counts toward the first attempt, so a run never takes longer than two limits.
        deadline = min(clock() + limit, started + attempt * limit)
        with span(f"attempt {attempt}", attempt=attempt) as attempt_span:
            outcome = await _attempt(services, claimed, redactor, trace, deadline)
            _describe(attempt_span, outcome)
        if isinstance(outcome, Submitted) or not outcome.temporary:
            break
    return outcome


async def _check_injection(services: AgentServices, purpose: str, trace: Trace) -> InjectionFlag:
    """Ask once. Whatever goes wrong here, the review goes on (spec 005, FR-015)."""
    settings = services.settings
    with recorded(
        Step("injection_check", settings.injection_check_model, {"purpose": purpose}), trace.add
    ) as step:
        try:
            async with (
                asyncio.timeout(settings.injection_check_timeout_seconds),
                services.open_ai(settings) as ai,
            ):
                answer = await ai.check_injection(purpose)
        except TimeoutError:
            problem = "time_limit"
        except AiCallFailed as exc:
            problem = exc.code
        except InvalidToolCall:
            problem = "invalid_answer"
        except Exception:
            logger.exception("The injection check failed unexpectedly")
            problem = "internal_error"
        else:
            if answer.possible_injection is not None:
                flag = "possible_injection" if answer.possible_injection else "no_sign"
                step.finish(flag, reasoning=answer.reasoning, usage=answer.usage)
                return flag
            problem = {"problem": "invalid_answer"}
            step.finish("not_checked", problem, usage=answer.usage, failed=True)
            return "not_checked"
        step.finish("not_checked", {"problem": problem}, failed=True)
        return "not_checked"


async def _attempt(
    services: AgentServices,
    claimed: ClaimedRun,
    redactor: Redactor,
    trace: Trace,
    deadline: float,
) -> Submitted | Failed:
    settings = services.settings
    outcome: Submitted | Failed = Failed("time_limit", temporary=True)
    timer = asyncio.timeout_at(deadline)
    try:
        async with (
            timer,
            services.open_ai(settings) as ai,
            services.open_bureau(settings) as bureau,
        ):
            outcome = await run_attempt(
                ai,
                Toolbox(claimed.application, claimed.application_date, bureau),
                first_messages(claimed.application, claimed.application_date, redactor),
                trace.add,
                model=settings.llm_model,
                step_limit=settings.agent_step_limit,
                deadline=deadline,
            )
    except TimeoutError:
        if not timer.expired():
            raise
    return outcome


def _reset_demo(services: AgentServices) -> None:
    if not services.settings.public_demo:
        return
    try:
        reset_demo_if_due(services.sessions, get_now())
    except Exception:
        logger.exception("The daily reset failed and will be tried again")


def _work(services: AgentServices, stopping: threading.Event) -> None:
    while not stopping.is_set():
        _reset_demo(services)
        try:
            reviewed = review_next_application(services)
        except Exception:  # For example the database is away: keep the worker alive.
            logger.exception("An agent worker could not process an application")
            reviewed = False
        if not reviewed:
            stopping.wait(POLL_SECONDS)


@contextmanager
def agent_workers() -> Iterator[None]:
    """Run the workers while the web application runs.

    A run that is still going on when the process stops is ended later by end_lost_runs().
    """
    services = services_from_settings()
    stopping = threading.Event()
    threads = [
        threading.Thread(
            target=_work, args=(services, stopping), name=f"agent-worker-{number}", daemon=True
        )
        for number in range(1, services.settings.agent_max_runs + 1)
    ]
    if threads and services.open_ai is None:
        logger.warning("GROQ_API_KEY is not set: every application will be referred to a human")
    # Before the first page is served, so nobody sees yesterday's data.
    _reset_demo(services)
    for thread in threads:
        thread.start()
    try:
        yield
    finally:
        stopping.set()
