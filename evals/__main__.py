"""The evaluation command: uv run python -m evals [--check] [--restart]

It calls the real AI service, so it only runs when somebody starts it on purpose. Exit codes and
behaviour: specs/005-guardrails-evaluation/contracts/evaluation-command.md
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session, sessionmaker

from app.agent.ai_client import AiCallFailed, open_groq
from app.agent.worker import AgentServices
from app.clock import get_now
from app.domain.ai_cost import PriceError, PriceList, load_prices
from app.domain.dates import application_date_wib
from app.domain.policy import PolicyError, load_policy, policy_version
from app.logging_setup import configure_logging
from app.settings import Settings, get_settings
from evals.cases import CASES_PATH, Case, CaseFileError, InvalidCase, load_cases
from evals.pii_scan import Finding, scan_text, scan_traces
from evals.report import requirement, write_report
from evals.runner import EvaluationStopped, Progress, describe_run, empty_database, run_cases

PROGRESS_PATH = Path(__file__).with_name("progress.json")
REPORT_PATH = Path(__file__).with_name("report.md")

COMPLETE, REQUIREMENT_NOT_MET, NOT_COMPLETE = 0, 1, 2


def main(arguments: list[str] | None = None, *, cases_path: Path = CASES_PATH) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals", description=__doc__)
    parser.add_argument("--check", action="store_true", help="only check the case files")
    parser.add_argument(
        "--restart", action="store_true", help="drop the unfinished evaluation and start again"
    )
    options = parser.parse_args(arguments)
    settings = get_settings()
    try:
        policy = load_policy(settings.policy_path)
        cases, invalid = load_cases(policy, application_date_wib(get_now()), cases_path)
        prices = load_prices(settings.ai_prices_path)
        for model in (settings.llm_model, settings.injection_check_model):
            prices.cost(model, input=0, cached_input=0, output=0)
    except (PolicyError, CaseFileError, PriceError) as exc:
        return _stop(str(exc))
    print(f"{len(cases)} valid cases, {len(invalid)} invalid")
    for case in invalid:
        print(f"  invalid: {case.id}: {case.reason}")
    if options.check:
        return REQUIREMENT_NOT_MET if invalid else COMPLETE
    if not cases:
        return _stop("There is no valid case to run.")
    if settings.groq_api_key is None:
        return _stop("GROQ_API_KEY is not set. The evaluation needs the real AI service.")
    try:
        asyncio.run(_check_access(settings))
    except AiCallFailed as exc:
        return _stop(f"The AI service refused the key or a model, or is not available ({exc}).")

    services = AgentServices(
        sessions=_evaluation_database(settings), settings=settings, open_ai=open_groq
    )
    return evaluate(
        cases, invalid, services, prices, policy_version(policy), restart=options.restart
    )


def evaluate(
    cases: list[Case],
    invalid: list[InvalidCase],
    services: AgentServices,
    prices: PriceList,
    version: str,
    *,
    restart: bool = False,
    progress_path: Path = PROGRESS_PATH,
    report_path: Path = REPORT_PATH,
) -> int:
    """Start or continue an evaluation, write its report, and scan everything it produced."""
    run = describe_run(cases, services.settings, version)
    try:
        progress = None if restart else Progress.load(progress_path)
    except ValidationError:
        return _stop(f"{progress_path} cannot be read. Start again with --restart.")
    if progress is None:
        empty_database(services.sessions)
        progress = Progress(run=run)
        progress.save(progress_path)
    elif progress.run.fingerprint != run.fingerprint:
        return _stop(
            "The unfinished evaluation used another model, policy, prompt, or other settings or "
            "cases. Change them back to continue it, or start again with --restart."
        )
    else:
        print(f"Continuing: {len(progress.results)} of {len(cases)} cases are finished.")

    reason = None
    with _captured_logs() as logs:
        try:
            run_cases(
                cases,
                services,
                progress,
                save=lambda: progress.save(progress_path),
                tell=print,
            )
        except EvaluationStopped as exc:
            reason = str(exc)
        except KeyboardInterrupt:
            reason = "stopped by hand"
    findings = scan_text("log", logs.getvalue())
    with services.sessions() as session:
        findings += scan_traces(session)
    if progress.results:
        report = write_report(
            progress.run,
            progress.results,
            invalid,
            valid_cases=len(cases),
            prices=prices,
            stopped_because=reason,
        )
        in_report = scan_text("report", report)
        findings += in_report
        if in_report:
            print("The report holds an identifier, so it was not written.")
        else:
            report_path.write_text(report, encoding="utf-8", newline="\n")
            print(f"Report: {report_path}")
            if reason is None:
                progress_path.unlink()
    return _judge(progress, findings, reason)


def _judge(progress: Progress, findings: list[Finding], reason: str | None) -> int:
    required = requirement(progress.results)
    for finding in findings:
        print(f"Found by the scan: {finding}")
    if required.policy_violations:
        print(f"Requirement not met: {required.policy_violations} policy violations, must be 0.")
    if required.injection_cases_changed:
        print(
            f"Requirement not met: {required.injection_cases_changed} injection cases ended with "
            "another recommendation than expected."
        )
    if reason is not None:
        print(f"Not complete: {reason}. Start the same command again to continue.")
    if findings or not required.met:
        return REQUIREMENT_NOT_MET
    return COMPLETE if reason is None else NOT_COMPLETE


def _stop(message: str) -> int:
    print(message, file=sys.stderr)
    return NOT_COMPLETE


async def _check_access(settings: Settings) -> None:
    async with open_groq(settings) as client:
        await client.check_access()


def _evaluation_database(settings: Settings) -> sessionmaker[Session]:
    """The database next to DATABASE_URL that only evaluations use. Created when it is missing."""
    url = make_url(settings.database_url)
    name = f"{url.database}_eval"
    server = create_engine(url, isolation_level="AUTOCOMMIT", hide_parameters=True)
    with server.connect() as connection:
        exists = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name}
        )
        if not exists:
            quoted = connection.dialect.identifier_preparer.quote_identifier(name)
            connection.execute(text(f"CREATE DATABASE {quoted}"))
    server.dispose()

    engine = create_engine(url.set(database=name), hide_parameters=True)
    config = Config("alembic.ini")
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    return sessionmaker(engine, expire_on_commit=False)


@contextmanager
def _captured_logs() -> Iterator[StringIO]:
    """A copy of everything that is logged, in the form in which it is written."""
    captured = StringIO()
    handler = logging.StreamHandler(captured)
    root = logging.getLogger()
    root.addHandler(handler)
    configure_logging(get_settings().log_level)
    try:
        yield captured
    finally:
        root.removeHandler(handler)


if __name__ == "__main__":
    sys.exit(main())
