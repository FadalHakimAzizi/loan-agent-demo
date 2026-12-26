"""Find full NIKs and phone numbers in logs, traces, and reports (spec 005, FR-011).

The patterns are written again here on purpose. If this used the masking code, a mistake in the
masking would also hide itself from the scan.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Recommendation, TraceStep

_IDENTIFIERS = {
    "NIK": re.compile(r"(?<!\d)00\d{14}(?!\d)"),
    "phone number": re.compile(r"(?<![\d+])(?:\+62|62|0)[ -]?8(?:[ -]?\d){7,11}(?!\d)"),
}
# About 2 in 1,000 random UUIDs contain something that looks like a phone number.
_UUID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.IGNORECASE)


@dataclass(frozen=True)
class Finding:
    place: str
    kind: str
    masked: str

    def __str__(self) -> str:
        return f"{self.place}: {self.kind} {self.masked}"


def scan_text(place: str, text: str) -> list[Finding]:
    """`place` names the text. A text of several lines is reported by line number."""
    findings = []
    for number, line in enumerate(text.splitlines(), start=1):
        line = _UUID.sub("<id>", line)
        for kind, pattern in _IDENTIFIERS.items():
            for match in pattern.finditer(line):
                digits = re.sub(r"\D", "", match.group())
                masked = "*" * (len(digits) - 4) + digits[-4:]
                findings.append(Finding(f"{place}, line {number}", kind, masked))
    return findings


def scan_traces(session: Session) -> list[Finding]:
    """Scan every text that an agent run has left in the database."""
    return [
        finding for place, text in _stored_texts(session) for finding in scan_text(place, str(text))
    ]


def _stored_texts(session: Session) -> Iterator[tuple[str, object]]:
    for step in session.scalars(select(TraceStep)):
        place = f"trace of run {step.run_id}, step {step.sequence}"
        for column in ("name", "input", "output", "reasoning"):
            yield f"{place}, {column}", getattr(step, column)
    for recommendation in session.scalars(select(Recommendation)):
        place = f"recommendation of application {recommendation.application_id}"
        for column in ("reasons", "replacement_reason"):
            yield f"{place}, {column}", getattr(recommendation, column)
