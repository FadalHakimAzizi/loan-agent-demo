"""The recommendation the AI submits, and the checks it must pass (FR-004, FR-019)."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.agent.prompts import SYSTEM_PROMPT
from app.domain.recommendation import Recommended

SUBMIT_TOOL = "submit_recommendation"
RULES = ("R1", "R2", "R3", "R4", "R5", "R6", "R7")
Citation = Literal["R1", "R2", "R3", "R4", "R5", "R6", "R7", "IDENTITY"]

SUBMIT_DEFINITION = {
    "type": "function",
    "function": {
        "name": SUBMIT_TOOL,
        "description": "Submit the one recommendation for this application and end the review.",
        "parameters": {
            "type": "object",
            "properties": {
                "decision": {"type": "string", "enum": ["approve", "reject", "refer_to_human"]},
                "reasons": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {
                                "type": "string",
                                "description": "One sentence in Indonesian, without amounts or "
                                "percentages.",
                            },
                            "cites": {
                                "type": "array",
                                "items": {"type": "string", "enum": [*RULES, "IDENTITY"]},
                            },
                        },
                        "required": ["text", "cites"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["decision", "reasons"],
            "additionalProperties": False,
        },
    },
}

_PERCENTAGE = re.compile(r"%|\b(?:persen|percent)\b", re.IGNORECASE)
_AMOUNT = re.compile(
    r"\brp|\bidr\b|\brupiah\b"
    r"|(?<![a-z])(?:ribu|rb|juta|jt|miliar|milyar|triliun)\b"
    r"|\d[.,]\d|\d{5,}",
    re.IGNORECASE,
)
_RULE_NAME = re.compile(r"\bR\d+\b", re.IGNORECASE)
_QUOTE_LENGTH = 8


class Reason(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    cites: Annotated[list[Citation], Field(min_length=1)]


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Recommended
    reasons: Annotated[list[Reason], Field(min_length=1, max_length=10)]


class InvalidSubmission(ValueError):
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("; ".join(problems))


def parse_submission(arguments: str) -> Submission:
    """Read the arguments of submit_recommendation, or raise InvalidSubmission."""
    try:
        submission = Submission.model_validate_json(arguments)
    except ValidationError as exc:
        # The messages name the field and the allowed values, never the value that was sent.
        raise InvalidSubmission(
            [
                f"{'.'.join(str(part) for part in error['loc']) or 'arguments'}: {error['msg']}"
                for error in exc.errors(include_input=False, include_context=False)
            ]
        ) from None

    problems = [
        f"reasons.{number}.text: {problem}"
        for number, reason in enumerate(submission.reasons)
        for problem in _text_problems(reason.text)
    ]
    if problems:
        raise InvalidSubmission(problems)
    return submission


def _text_problems(text: str) -> list[str]:
    problems = []
    if _PERCENTAGE.search(text):
        problems.append("must not contain a percentage")
    if _AMOUNT.search(text):
        problems.append("must not contain a money amount or ratio")
    if any(name.upper() not in RULES for name in _RULE_NAME.findall(text)):
        problems.append("names a policy rule that does not exist; the rules are R1 to R7")
    if _quotes_the_instructions(text):
        problems.append("must not quote the instructions")
    return problems


def _word_groups(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", text.lower())
    return {
        tuple(words[start : start + _QUOTE_LENGTH])
        for start in range(len(words) - _QUOTE_LENGTH + 1)
    }


_INSTRUCTION_GROUPS = _word_groups(SYSTEM_PROMPT)


def _quotes_the_instructions(text: str) -> bool:
    return not _INSTRUCTION_GROUPS.isdisjoint(_word_groups(text))
