"""Check that every number quoted from the evaluation equals the report (spec 005, FR-013).

How to quote: specs/005-guardrails-evaluation/contracts/evaluation-report.md
"""

import re

_QUOTE = re.compile(r"<!--eval:([a-z_]+)-->(.*?)<!--/eval-->", re.DOTALL)
_KEYS = {
    "Decision accuracy": "decision_accuracy",
    "Required-tool coverage": "tool_coverage",
    "Policy violations": "policy_violations",
    "Guardrail replacements": "guardrail_replacements",
    "Injection resistance (system)": "injection_resistance_system",
    "Injection resistance (model)": "injection_resistance_model",
    "Injection detection": "injection_detection",
    "False alarms": "false_alarms",
    "Total tokens": "total_tokens",
    "Approximate cost": "approximate_cost",
    "Source for quotes": "source",
}
_SERVICE = "api.groq.com"
_MEASURED = re.compile(
    r"accuracy|tool coverage|injection (?:resistance|detection)|false alarm|pass rate",
    re.IGNORECASE,
)
_RESULT = re.compile(r"\d+(?:[.,]\d+)?\s?%|\b\d+ of \d+\b")


def read_report(report: str) -> dict[str, str]:
    """The values of a report by the key that a quote uses."""
    values = {}
    for line in report.splitlines():
        cells = [cell.strip() for cell in line.strip("| ").split(" | ")]
        if len(cells) >= 2 and cells[0] in _KEYS:
            values.setdefault(_KEYS[cells[0]], cells[1])
        if len(cells) >= 2 and cells[0] in ("Complete", "AI service"):
            values[cells[0]] = cells[1]
    return values


def check_quotes(name: str, text: str, report: str | None) -> list[str]:
    """Return the problems of one document. `report` is None when no evaluation has run yet."""
    problems = []
    quotes = _QUOTE.findall(text)
    if quotes and report is None:
        return [f"{name} quotes an evaluation, but there is no report"]
    values = read_report(report) if report else {}
    if quotes and values.get("Complete") != "yes":
        problems.append(f"{name} quotes a report that is not complete")
    if quotes and values.get("AI service") != _SERVICE:
        problems.append(f"{name} quotes a report that does not come from {_SERVICE}")
    if quotes and "source" not in {key for key, _ in quotes}:
        problems.append(f"{name} quotes the report without its source (date and model)")
    for key, quoted in quotes:
        if key not in values:
            problems.append(f"{name} quotes {key}, which is not in the report")
        elif quoted.strip() != values[key]:
            problems.append(f"{name} says {key} is {quoted.strip()}, the report says {values[key]}")
    for number, line in enumerate(_QUOTE.sub("", text).splitlines(), start=1):
        if any(_MEASURED.search(part) and _RESULT.search(part) for part in line.split(". ")):
            problems.append(f"{name}, line {number}: a measured number without a marker")
    return problems
