"""Trace steps: every AI call and tool call of a run, masked and stored as soon as it ends.

Each step is committed on its own, so the trace of a run that crashes is complete up to the crash.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from app.agent.ai_client import TokenUsage
from app.clock import get_now
from app.db.models import TraceStep
from app.domain.masking import Redactor

Kind = Literal["ai_call", "tool_call", "injection_check"]
# Called with the model and the tokens of every AI call.
RecordUsage = Callable[[str, TokenUsage], None]


@dataclass
class Step:
    """A step while it is running. `finish()` fills in how it ended."""

    kind: Kind
    name: str
    input: dict[str, Any]
    started_at: datetime = field(default_factory=get_now)
    _clock: float = field(default_factory=time.perf_counter)
    # What stays when the time limit cancels the step.
    result: str = "time_limit"
    failed: bool = True
    output: dict[str, Any] = field(default_factory=dict)
    reasoning: str | None = None
    usage: TokenUsage = TokenUsage()
    duration_ms: int = 0

    def finish(
        self,
        result: str,
        output: dict[str, Any] | None = None,
        *,
        reasoning: str | None = None,
        usage: TokenUsage | None = None,
        failed: bool = False,
    ) -> None:
        self.result = result
        self.failed = failed
        self.output = output or {}
        self.reasoning = reasoning
        self.usage = usage or TokenUsage()

    def stop_clock(self) -> None:
        self.duration_ms = round((time.perf_counter() - self._clock) * 1000)


class Trace:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        run_id: UUID,
        redactor: Redactor,
        record_usage: RecordUsage,
    ) -> None:
        self._sessions = sessions
        self._record_usage = record_usage
        self._run_id = run_id
        self._redactor = redactor
        self._sequence = 0
        self.attempt = 1

    def add(self, step: Step) -> None:
        self._sequence += 1
        has_tokens = step.kind != "tool_call"
        if has_tokens:
            # Before the step is stored, so a failing database cannot hide usage from the budget.
            self._record_usage(step.name, step.usage)
        clean = self._redactor
        with self._sessions.begin() as session:
            session.add(
                TraceStep(
                    run_id=self._run_id,
                    sequence=self._sequence,
                    attempt=self.attempt,
                    kind=step.kind,
                    name=clean.text(step.name)[:100],
                    result=step.result,
                    input=clean.data(step.input),
                    output=clean.data(step.output),
                    reasoning=clean.text(step.reasoning) if step.reasoning else None,
                    started_at=step.started_at,
                    duration_ms=step.duration_ms,
                    input_tokens=step.usage.input if has_tokens else None,
                    cached_input_tokens=step.usage.cached_input if has_tokens else None,
                    output_tokens=step.usage.output if has_tokens else None,
                )
            )
