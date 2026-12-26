# Implementation Plan: Guardrails and Evaluation

**Branch**: `feat/005-guardrails-evaluation` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/005-guardrails-evaluation/spec.md`

## Summary

Four parts. (1) Before an agent run, a small AI model checks the purpose for signs of an instruction
injection. The answer is stored with the application and in the trace and decides nothing. (2) An
evaluation command runs the scenario files in `evals/cases/` through the real flow with the real AI,
one after the other, saves every finished case, and writes `evals/report.md`. It can stop at the
daily limit and continue later. (3) The same injection scenarios run in the regular tests with a
stand-in that obeys the injected text. (4) Automatic checks: no regular test may reach the AI
service, no log, trace, or report may contain a full NIK or phone number, and every quoted number
must equal the report.

## Technical Context

**Language/Version**: Python 3.12, managed with uv

**Primary Dependencies**: no new package. `groq` 1.7 (structured outputs for the check), PyYAML for
the case and price files, SQLAlchemy, Alembic, and the bureau of feature 002.

**Storage**: PostgreSQL 17. Migration `0005` adds two columns to `applications` and a kind of trace
step. The evaluation uses its own database, `<database>_eval`. The progress of an evaluation is a
local file.

**Testing**: pytest with the scripted stand-in of feature 003. No AI service key and no network.

**Target Platform**: the evaluation runs on a developer's machine. The check runs inside the app.

**Project Type**: Web service with an extra command-line tool in the same repository.

**Performance Goals**: the check adds at most 10 seconds to a run and nothing to the submission.

**Constraints**: the free Groq plan allows 100 requests and 200,000 tokens a day for the main model,
so one evaluation needs about two days there; it must stop and continue without losing cases.

**Scale/Scope**: 23 scenarios, one report, one developer at a time.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | How this plan complies | Status |
|---|---|---|
| I. Deterministic money logic | The check and the evaluation read results and change none. Cost is computed with `Decimal` from recorded tokens. | Pass |
| II. Human approval before money moves | Nothing here changes a status or a decision. | Pass |
| III. Untrusted input and privacy | The check gets only the masked purpose, marked as data. A scan proves the masking in logs, traces, and reports. | Pass |
| IV. Synthetic data and no secrets | Scenario applicants come from the bureau catalog (NIKs start with `00`). The key comes from the environment. | Pass |
| V. Tests first for deterministic logic | Case validation, measures, cost, and the scan are tested before they are written. The regular suite needs no key and fails on any call to the AI service. | Pass |
| VI. Evidence-backed claims | The report is only written by a real run. A test compares every quoted number with it. No report is committed until someone runs the evaluation. | Pass |
| VII. Verified dependencies | Groq models, limits, prices, and structured outputs were checked with Context7 and the official pages on 2026-12-26; see [research.md](research.md). | Pass |
| VIII. Visible core skills | The evaluation runs our own loop, MCP server, and adapter. No evaluation framework hides the measures. | Pass |
| IX. Simple and explainable | One command, YAML files, one Markdown report. No evaluation service and no dashboard. | Pass |

**Result**: all gates pass. No violations to justify.

**Re-check after Phase 1 design**: still passing.

## Project Structure

### Documentation (this feature)

```text
specs/005-guardrails-evaluation/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── evaluation-cases.md   # the case files and how they are checked
│   ├── evaluation-command.md # python -m evals: options, exit codes, resuming
│   ├── evaluation-report.md  # the report and how to quote it
│   └── injection-check.md    # request, results, and the new part of GET /applications/{id}
├── checklists/
└── tasks.md                  # created by /speckit-tasks
```

### Source Code (repository root)

```text
app/
├── settings.py               # + model and time limit of the injection check, price file
├── domain/ai_cost.py         # new: price file and cost of token counts
├── agent/
│   ├── ai_client.py          # + the injection check request
│   ├── prompts.py            # + instructions of the check
│   ├── runs.py               # + store the flag; "not checked" when there was no check
│   └── worker.py             # + run the check before the first attempt
├── api/schemas.py            # + injection_check
└── db/                       # + two columns, one kind of trace step, migration 0005
config/ai_prices.yaml         # new: list prices and the date they were checked
evals/
├── __main__.py               # new: the command
├── cases/*.yaml              # new: one file per category
├── cases.py                  # new: load and check the cases
├── runner.py                 # new: run, save, stop, resume
├── report.py                 # new: measures and Markdown
├── pii_scan.py               # new: the scan, also used by the regular tests
├── quotes.py                 # new: compare quoted numbers with the report
└── report.md                 # written by a real evaluation only
tests/
├── conftest.py               # + block the AI service, scan logs and traces
├── agent/test_injection_check.py
└── evals/                    # tests of everything in evals/, and the injection scenarios
Makefile                      # new: `make eval` (named in AGENTS.md section 6)
```

**Structure Decision**: `evals/` uses the application's own functions (submit, review, load) and
nothing in `app/` imports from `evals/`. Prices live in `config/` because feature 007 needs the same
cost for its daily budget.

## Complexity Tracking

No constitution violations; nothing to justify.
