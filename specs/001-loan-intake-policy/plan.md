# Implementation Plan: Loan Application Intake and Policy Evaluation

**Branch**: `feat/001-loan-intake-policy` | **Date**: 2026-11-29 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-loan-intake-policy/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Applicants submit a loan application through `POST /applications`. The system validates it,
calculates the annuity installment with `Decimal`, runs the seven policy rules (R1–R7) from
`config/policy.yaml`, and stores the application with an append-only evaluation and one rule
result per rule. Credit information never comes from the applicant; it enters only through an
internal evaluation step (a Python function used by tests now and by the agent in feature 003).
`GET /applications/{id}` returns the application with the NIK masked and a summary of its latest
evaluation above the chronological history. A masking formatter keeps full NIKs and phone numbers
out of every log line. The feature also sets up the repository with uv, Ruff, pytest, PostgreSQL
through Docker Compose, Alembic migrations, `.env.example`, and GitHub Actions CI.

## Technical Context

**Language/Version**: Python 3.12, managed with uv

**Primary Dependencies**: FastAPI (with the `standard` extra for the dev server), Pydantic v2,
pydantic-settings, SQLAlchemy 2 (sync ORM), Alembic, psycopg 3 (binary), PyYAML, tzdata. Dev:
pytest, httpx (for FastAPI's TestClient), ruff.

**Storage**: PostgreSQL 17 (docker compose locally, a service container in CI). Schema managed
by Alembic migrations.

**Testing**: pytest. Pure unit tests for domain logic (no database). API and persistence tests
against a real PostgreSQL test database prepared with `alembic upgrade head`. The `live` marker
is registered and deselected by default for later features (constitution principle V).

**Target Platform**: Linux container in the cloud later (feature 007); developers run on Windows
and other platforms.

**Project Type**: Web service (FastAPI) with a domain package.

**Performance Goals**: 95% of submissions answered within 2 seconds in the demo environment
(spec SC-006). Demo traffic only.

**Constraints**: Money exact to the rupiah with `Decimal` (FR-015); no float anywhere on a money
path. No unmasked NIK or phone number in logs or error responses (FR-017, User Story 1 scenario 5).
Deterministic evaluation (FR-014). No API key needed for any test.

**Scale/Scope**: Hundreds of demo applications; 7 rules; 2 HTTP endpoints; 1 internal evaluation
step.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | How this plan complies | Status |
|---|---|---|
| I. Deterministic money logic | Installment, ratio, and all seven rules are pure Python with `Decimal`; the ratio rule compares `existing + installment <= max_ratio × income`, so no division or rounding affects the decision. No AI in this feature. | Pass |
| II. Human approval before money moves | Not touched: no approval or disbursement in this feature. | N/A |
| III. Untrusted input and privacy | The purpose is stored as written and read by no rule. A masking log formatter masks NIKs and phone numbers in every line, including tracebacks. Validation errors never echo input values. | Pass |
| IV. Synthetic data and no secrets | NIK must be 16 digits starting with "00". `.env` stays gitignored; `.env.example` holds placeholders only. `docker-compose.yml` reads the database password from `.env` and contains none (research.md decision 13). Test fixtures use synthetic data. | Pass |
| V. Tests first for deterministic logic | Every rule, the installment, the ratio, age and date helpers, masking, and policy validation get unit tests before or with the code. The suite needs no API key. | Pass |
| VI. Evidence-backed claims | No metrics are claimed. | N/A |
| VII. Verified dependencies | Every library API was checked with Context7; IDs are listed in [research.md](research.md). | Pass |
| VIII. Visible core skills | Not touched: no agent loop or MCP in this feature. | N/A |
| IX. Simple and explainable | Sync SQLAlchemy, a policy file read on each evaluation, pure rule functions, one use-case module. No extra frameworks or layers. | Pass |

**Result**: all gates pass. No violations to justify.

**Re-check after Phase 1 design**: still passing. The data model keeps evaluations append-only
(no update or delete paths), the contracts never return a full NIK, and the policy contract
validates values before use (FR-013).

## Project Structure

### Documentation (this feature)

```text
specs/001-loan-intake-policy/
├── plan.md              # This file
├── research.md          # Phase 0: decisions and Context7 IDs
├── data-model.md        # Phase 1: tables, fields, validation
├── quickstart.md        # Phase 1: how to run and check the feature
├── contracts/
│   ├── http-api.md          # POST /applications, GET /applications/{id}
│   ├── evaluation-step.md   # the internal evaluation step (Python interface)
│   └── policy-file.md       # config/policy.yaml format and validation
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks), not created here
```

### Source Code (repository root)

```text
app/
├── main.py                  # FastAPI app, routers, validation error handler
├── settings.py              # pydantic-settings Settings and the cached get_settings()
├── clock.py                 # get_now(), overridden in tests with a fixed time
├── logging_setup.py         # MaskingFormatter for root, Uvicorn error, and access handlers
├── applications.py          # use cases: submit_application, evaluate_application, get_application
├── api/
│   ├── __init__.py
│   ├── applications.py      # routes for POST /applications and GET /applications/{id}
│   ├── errors.py            # the shared error body (never contains submitted values)
│   └── schemas.py           # request and response models (Pydantic)
├── domain/
│   ├── __init__.py
│   ├── money.py             # annuity installment, debt-service ratio
│   ├── dates.py             # WIB application date, age in completed years, last installment date
│   ├── limits.py            # input bounds shared by validation and storage
│   ├── policy.py            # Policy model, load_policy(), policy version hash
│   ├── rules.py             # R1–R7, evaluate() -> EvaluationResult
│   ├── reasons.py           # Indonesian reasons and number formatting
│   └── masking.py           # mask_nik(), mask_text()
├── db/
│   ├── __init__.py
│   ├── base.py              # DeclarativeBase
│   ├── models.py            # Application, Evaluation, RuleResult
│   ├── session.py           # engine, SessionLocal, get_session dependency
│   ├── repository.py        # insert and load functions (no update or delete)
│   └── migrations/          # Alembic env.py and versions/
├── agent/                   # empty package, feature 003
└── web/                     # empty package, feature 006

config/
└── policy.yaml

tests/
├── conftest.py              # database fixtures (alembic upgrade, truncate between tests)
├── postgres-init.sql        # run by docker compose on first start: creates the test database
├── unit/                    # money, dates, rules, reasons, masking, policy loading
└── api/                     # POST/GET endpoints and the evaluation step against PostgreSQL

.github/workflows/ci.yml     # ruff check, ruff format --check, pytest with a PostgreSQL service
alembic.ini
docker-compose.yml
pyproject.toml
uv.lock
.env.example
```

**Structure Decision**: single web-service project following the repository layout in AGENTS.md
section 7. Business rules live in `app/domain` and have no database or web imports, so they are
unit-tested on their own. `app/applications.py` is the thin use-case layer that both the HTTP
routes and, later, the agent (feature 003) call. No new top-level folder is added: the SQL file
that creates the test database lives in `tests/`, and docker compose mounts it.

## Complexity Tracking

No constitution violations; nothing to justify.
