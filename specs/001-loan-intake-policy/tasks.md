---

description: "Task list for feature 001: loan application intake and policy evaluation"
---

# Tasks: Loan Application Intake and Policy Evaluation

**Input**: Design documents from `specs/001-loan-intake-policy/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included. Constitution principle V requires tests written before or with every rule,
calculation, and state change, and the spec's success criteria (SC-001 to SC-005) are verified by
tests. Write each test task first and see it fail before its implementation task.

**Organization**: Tasks are grouped by user story so each story can be implemented and tested on
its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: The user story the task belongs to (US1–US4)
- Constrained fields are cited as `data-model.md <table>.<column>`; the constraint itself is in
  data-model.md and is not repeated here

## Path Conventions

Single web-service project at the repository root (plan.md, Project Structure): `app/`,
`tests/`, `config/`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Repository tooling that every later task needs.

- [X] T001 Create the package skeleton with empty `__init__.py` files: `app/`, `app/api/`, `app/domain/`, `app/db/`, `app/agent/`, `app/web/`, `tests/`, `tests/unit/`, `tests/api/`, and the folder `config/`
- [X] T002 Initialise the uv project in `pyproject.toml` (name `loan-agent`, `requires-python = ">=3.12"`), add runtime dependencies with `uv add "fastapi[standard]" pydantic-settings sqlalchemy alembic "psycopg[binary]" pyyaml tzdata` and the dev group with `uv add --dev pytest httpx ruff`, and commit the generated `uv.lock` (research.md decisions 1, 8, 12)
- [X] T003 Configure Ruff in `pyproject.toml`: `[tool.ruff]` with `line-length = 100` and `target-version = "py312"`, and `[tool.ruff.lint]` with `select = ["E", "F", "I", "UP", "B", "SIM"]` (research.md decision 12)
- [X] T004 Configure pytest in `pyproject.toml` under the native `[tool.pytest]` table (pytest 9): `testpaths = ["tests"]`, `addopts = ["-ra", "--strict-markers", "-m", "not live"]`, and the `live` marker described as "calls the real AI service; run only on purpose" (constitution principle V)
- [X] T005 [P] Create `docker-compose.yml` with a `postgres:17` service (database `loan_agent`, a `pg_isready` health check, host port `${POSTGRES_HOST_PORT:-5433}` mapped to 5432, a named volume) that mounts `tests/postgres-init.sql` into `/docker-entrypoint-initdb.d/`; the password comes from `${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD in .env}` and no password is written in the file (research.md decision 13). Create `tests/postgres-init.sql` that runs `CREATE DATABASE loan_agent_test;`
- [X] T006 [P] Create `.env.example` with `POSTGRES_PASSWORD=change-me-local-only`, placeholder values for `DATABASE_URL` and `TEST_DATABASE_URL` (both `postgresql+psycopg://...` on localhost, using the same password), `POLICY_PATH=config/policy.yaml`, and `LOG_LEVEL=INFO`; no real secrets (constitution principle IV, research.md decision 13)
- [X] T007 [P] Create `.github/workflows/ci.yml` that runs on pull requests and on pushes to `main`: a `postgres:17` service with `POSTGRES_DB=loan_agent_test` and `pg_isready` health checks, `astral-sh/setup-uv` with `python-version: "3.12"` and `enable-cache: true`, then `uv sync --locked`, `uv run ruff check`, `uv run ruff format --check`, and `uv run pytest` with `TEST_DATABASE_URL` set (research.md decision 12)
- [X] T008 [P] Create `config/policy.yaml` with the initial demo values and the format in `contracts/policy-file.md` (spec, Lending policy rules)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Settings, masking, policy loading, the database schema, and the test fixtures that
all user stories use.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T009 Implement `Settings` with pydantic-settings and the cached `get_settings()` (`@lru_cache`) in `app/settings.py`: `database_url`, `test_database_url` (optional), `policy_path` (default `config/policy.yaml`), and `log_level`, read from environment variables and `.env`; and `get_now()` returning the current UTC time in `app/clock.py` (research.md decisions 14 and 15)
- [X] T010 [P] Write unit tests for masking in `tests/unit/test_masking.py`: `mask_nik("0012345678901234") == "************1234"`; `mask_text()` masks every 16-digit run and every Indonesian mobile number written as `08…`, `628…`, or `+628…`, with or without spaces or dashes, keeping only the last 4 digits; text without identifiers is unchanged (spec FR-017, Assumptions)
- [X] T011 Implement `mask_nik()` and `mask_text()` in `app/domain/masking.py` so that T010 passes (research.md decision 7)
- [X] T012 [P] Write unit tests for policy loading in `tests/unit/test_policy.py`: the initial file loads; each refusal case in `contracts/policy-file.md` (missing file, invalid YAML, missing or unknown field, minimum above maximum, negative value, ratio or rate outside 0–1, credit score outside 300–850) raises `PolicyError` naming the field; the version stays the same after editing a comment or `name`, and changes after editing any value (spec FR-012, FR-013)
- [X] T013 Implement the `Policy` model, `load_policy(path)`, `policy_version(policy)`, and `PolicyError` in `app/domain/policy.py` with `yaml.safe_load` and Pydantic validation, decimals read from strings, so that T012 passes (research.md decision 3, `contracts/policy-file.md`)
- [X] T014 [P] Create the declarative base in `app/db/base.py` and the ORM models `Application`, `Evaluation`, and `RuleResult` in `app/db/models.py`, with the types, nullability, keys, and check constraints of data-model.md `applications.id`, `applications.full_name`, `applications.nik`, `applications.birth_date`, `applications.monthly_income`, `applications.requested_amount`, `applications.tenor_months`, `applications.purpose`, `applications.status`, `applications.submitted_at`, `applications.application_date`, `evaluations.id`, `evaluations.application_id`, `evaluations.sequence`, `evaluations.evaluated_at`, `evaluations.policy_version`, `evaluations.monthly_interest_rate`, `evaluations.installment`, `evaluations.debt_service_ratio`, `evaluations.credit_score`, `evaluations.current_days_overdue`, `evaluations.existing_monthly_installments`, `evaluations.credit_source`, `evaluations.outcome`, `rule_results.evaluation_id`, `rule_results.rule_code`, `rule_results.result`, `rule_results.compared`, `rule_results.threshold`, and `rule_results.reason`
- [X] T015 [P] Create the engine, `SessionLocal`, and the `get_session()` dependency (with `yield` and close) in `app/db/session.py`, using `get_settings().database_url` (research.md decision 1)
- [X] T016 Set up Alembic: `alembic.ini` at the repository root with `script_location = app/db/migrations`, and `app/db/migrations/env.py` that sets `target_metadata = Base.metadata`, reads the URL from `Settings`, and uses a connection passed in `config.attributes["connection"]` when one is given (research.md decision 11)
- [X] T017 Write the first migration `app/db/migrations/versions/0001_create_application_tables.py` creating the three tables of data-model.md, including the `applications.nik` check constraint, the unique pair (`evaluations.application_id`, `evaluations.sequence`), and the primary key (`rule_results.evaluation_id`, `rule_results.rule_code`)
- [X] T018 Write the shared fixtures in `tests/conftest.py`: run `alembic.command.upgrade(cfg, "head")` once per session against `TEST_DATABASE_URL`; truncate the three tables after each test; provide a database session, a `TestClient` with `app.dependency_overrides[get_session]` and `app.dependency_overrides[get_now]` set to the fixed time `2026-11-29T03:00:00Z`, a `fixed_now` fixture with that same time for direct calls, and a `policy_file` fixture that copies `config/policy.yaml` to a temporary path, sets `POLICY_PATH` with `monkeypatch.setenv`, and calls `get_settings.cache_clear()` before and after (research.md decisions 14 and 15)
- [X] T019 Create the FastAPI app in `app/main.py` and register a `RequestValidationError` handler that returns HTTP 422 with `{"errors": [{"field", "code", "message"}]}` built from `exc.errors()` without `input` or `ctx` values, plus the `not_found` error body of `contracts/http-api.md` (research.md decision 6); routers are added later by T033 and T036

**Checkpoint**: settings, masking, policy loading, schema, migrations, and fixtures are ready.

---

## Phase 3: User Story 1 - Submit an application and get a policy evaluation (Priority: P1) 🎯 MVP

**Goal**: An applicant submits an application and gets it stored with an evaluation of R1–R7; the
internal evaluation step adds evaluations that use credit information.

**Independent Test**: submit synthetic applications through `POST /applications`, evaluate each
again with `evaluate_application()` and prepared credit information, and compare the installment,
ratio, rule results, and outcome with the hand-prepared reference table.

### Tests for User Story 1 ⚠️ write first, see them fail

- [X] T020 [P] [US1] Write unit tests for money in `tests/unit/test_money.py`: the annuity installment rounded up to the rupiah for at least 20 reference cases (including 20,000,000 over 12 months at 1.5% giving 1,833,600, and a rate of 0); the ratio-within-limit check by multiplication, including a ratio exactly at the maximum; the ratio shown with 2 decimals rounded half up (spec FR-004, FR-005, FR-015, SC-002)
- [X] T021 [P] [US1] Write unit tests for dates in `tests/unit/test_dates.py`: the application date in `Asia/Jakarta` for times just before and after midnight WIB; age in completed years; a 29 February birthday counted as 1 March in non-leap years; the last installment date as the application date plus the tenor, with the day clamped to the end of the month (spec Assumptions, research.md decision 8)
- [X] T022 [P] [US1] Write unit tests for the rules in `tests/unit/test_rules.py`: each of R1–R7 passing, failing, and (R3–R5) not evaluated; every boundary and one-step-past case in the spec's Edge Cases; income 0 failing R3 even without credit information; a thin file making R4 not evaluated; the outcome rule of FR-007; the same inputs giving the same result twice (FR-014); and a different purpose giving the same result (FR-016)
- [X] T023 [P] [US1] Write unit tests for reasons in `tests/unit/test_reasons.py`: `format_rupiah(Decimal("3000000")) == "Rp3.000.000"`, `format_percent(Decimal("46.2")) == "46,20%"`, and one Indonesian reason for each rule and result (spec FR-006)
- [X] T024 [P] [US1] Write API tests in `tests/api/test_submit_application.py`: User Story 1 scenario 1 (201, outcome `incomplete`, R3–R5 not evaluated, installment returned); scenario 5 (an invalid NIK gives 422 `nik_format`, the response does not contain the NIK, nothing is stored); a body with `credit_score` gives 422 `extra_forbidden`; each FR-002 field rule; an income, amount, or tenor above the upper bounds of data-model.md gives 422, not 500; an amount or tenor outside the product range but within those bounds is stored with a failed R6 or R7; the same NIK twice gives two applications with different random identifiers. All ages are computed against the fixed clock from T018
- [X] T025 [P] [US1] Write tests for the evaluation step in `tests/api/test_evaluation_step.py`: scenario 2 (full credit information gives `passed` with a ratio, and the first evaluation is unchanged); scenario 3 (a ratio above the maximum fails R3 with a reason naming the ratio and the limit); scenario 4 (no credit score gives `incomplete`); partly missing credit information; invalid credit information raises a validation error; an unknown identifier raises `ApplicationNotFound`; sequence numbers 1, 2, 3 (spec FR-008, FR-010)

### Implementation for User Story 1

- [X] T026 [P] [US1] Implement `annuity_installment()`, `ratio_within_limit()`, and `debt_service_ratio()` in `app/domain/money.py` with `Decimal`, exact installment intermediates, and a 28-digit context for the display ratio, so that T020 passes (research.md decision 2)
- [X] T027 [P] [US1] Implement `application_date_wib()`, `age_in_completed_years()`, and `add_months()` in `app/domain/dates.py` with `zoneinfo.ZoneInfo("Asia/Jakarta")`, so that T021 passes (research.md decision 8)
- [X] T028 [P] [US1] Implement `format_rupiah()`, `format_percent()`, and the per-rule reason builders in `app/domain/reasons.py`, so that T023 passes (research.md decision 10)
- [X] T029 [US1] Implement `ApplicationInput`, `CreditInfo` (rules of data-model.md `evaluations.credit_score`, `evaluations.current_days_overdue`, `evaluations.existing_monthly_installments`, and `evaluations.credit_source`), `RuleResult` (values of data-model.md `rule_results.rule_code` and `rule_results.result`), `EvaluationResult` (values of data-model.md `evaluations.outcome`), and the pure `evaluate()` in `app/domain/rules.py`, so that T022 passes; depends on T013 and T026–T028
- [X] T030 [US1] Implement `insert_application()`, `insert_evaluation()` (which assigns the next data-model.md `evaluations.sequence` under a per-application lock for reevaluations), and `load_application()` (evaluations oldest first, each with its seven rule results) in `app/db/repository.py`, with no update or delete function (spec FR-010). Widen data-model.md `evaluations.monthly_interest_rate`, `evaluations.installment`, and `evaluations.debt_service_ratio` in `app/db/models.py` and migration `0002` to preserve accepted values.
- [X] T031 [US1] Implement the request model `ApplicationCreate` in `app/api/schemas.py` with `extra="forbid"` and the input rules of data-model.md `applications.full_name`, `applications.nik`, `applications.birth_date`, `applications.monthly_income`, `applications.requested_amount`, `applications.tenor_months`, and `applications.purpose`, using the error code `nik_format` for the NIK; add the response models `RuleOut`, `EvaluationOut`, and `ApplicationCreatedOut` as in `contracts/http-api.md`
- [X] T032 [US1] Implement `submit_application(session, data, now)` (sets data-model.md `applications.status` to `submitted`, `applications.submitted_at` from `now`, and `applications.application_date` from `now` in WIB; evaluates without credit information; stores) and `evaluate_application()` with `ApplicationNotFound` in `app/applications.py`, as in `contracts/evaluation-step.md`. Both load the policy with `load_policy(get_settings().policy_path)` on every call, with no caching (spec FR-012)
- [X] T033 [US1] Implement the `POST /applications` route returning 201 and `ApplicationCreatedOut` in `app/api/applications.py`, taking `now` from `Depends(get_now)`, and include its router in `app/main.py`, so that T024 and T025 pass

**Checkpoint**: User Story 1 works on its own: submissions are evaluated and stored, and the
internal step adds credit-based evaluations.

---

## Phase 4: User Story 2 - Review why an application passed or failed (Priority: P2)

**Goal**: A reader retrieves an application with every evaluation and every rule result, with the
NIK masked.

**Independent Test**: retrieve applications created by User Story 1 and confirm that the record
alone shows which rules failed and why.

### Tests for User Story 2 ⚠️ write first, see them fail

- [X] T034 [P] [US2] Write API tests in `tests/api/test_get_application.py`: `GET /applications/{id}` returns `nik_masked` and never the full NIK; every evaluation appears oldest first with its sequence, time, policy version, installment, `debt_service_ratio_percent` (a string with two decimals when the ratio can be calculated; null when income is zero or existing installments are missing), credit block, outcome, and seven rules with reasons; an unknown UUID and a value that is not a UUID both give the same 404 body (spec User Story 2, FR-011)

### Implementation for User Story 2

- [X] T035 [US2] Add the response models `ApplicationOut` (with `nik_masked` built by `mask_nik()` from data-model.md `applications.nik`) and `EvaluationDetailOut` (with the credit block) to `app/api/schemas.py`, as in `contracts/http-api.md`
- [X] T036 [US2] Implement `get_application()` in `app/applications.py` and the `GET /applications/{id}` route in `app/api/applications.py`, answering 404 `not_found` for unknown or malformed identifiers, so that T034 passes

**Checkpoint**: User Stories 1 and 2 both work on their own.

---

## Phase 5: User Story 3 - Keep identifiers out of logs (Priority: P2)

**Goal**: No log line, error message, or traceback contains a full NIK or phone number.

**Independent Test**: run every submission and retrieval scenario, including rejected ones, and
scan everything logged for full NIKs and phone numbers.

### Tests for User Story 3 ⚠️ write first, see them fail

- [X] T037 [P] [US3] Write unit tests for the formatter in `tests/unit/test_logging_setup.py`: `MaskingFormatter` masks identifiers in the message, in `%`-style arguments, and in a formatted exception traceback (research.md decision 7)
- [X] T038 [US3] Write the log scans: in `tests/api/test_log_masking.py`, run valid and rejected submissions, a purpose that contains a phone number, and retrievals, and assert that the NIK shows only its last 4 digits; in `tests/conftest.py`, add a session-wide capture of formatted logs and fail the run if any full NIK (16 digits starting with `00`) or unmasked phone number appears (spec User Story 3, SC-005). Not parallel with T018 (same `tests/conftest.py`)

### Implementation for User Story 3

- [X] T039 [US3] Implement `MaskingFormatter` and `configure_logging(level)` in `app/logging_setup.py`. Apply `mask_text()` after formatting and wrap the root and Uvicorn handlers during FastAPI startup in `app/main.py`, so that T037 passes.
- [X] T040 [US3] Log successful submissions and reevaluations in `app/applications.py` after commit. Log the masked NIK, outcome, sequence, and policy version for submissions, and the sequence and policy version for reevaluations. Log rejected fields and codes through the shared validation response in `app/api/errors.py`, so that T038 passes.

**Checkpoint**: User Stories 1–3 work, and the logs are masked.

---

## Phase 6: User Story 4 - Change policy values without changing code (Priority: P3)

**Goal**: A change to `config/policy.yaml` applies to the next evaluation, earlier evaluations keep
their values, and an invalid policy is never used.

**Independent Test**: evaluate an application, change one policy value, evaluate again, and
confirm only the new evaluation reflects it and records the new version.

### Tests for User Story 4 ⚠️ write first, see them fail

- [X] T041 [P] [US4] Write API tests in `tests/api/test_policy_changes.py` using the `policy_file` fixture. Lowering the ratio limit from 40% to 35% makes a 38% application fail R3 under a new policy version and preserves the earlier evaluations (SC-004). An invalid, missing, or unreadable file gives HTTP 503. An invalid policy causes the internal evaluation step to raise `PolicyError` and leaves storage unchanged. Cover exact decimal versioning in `tests/unit/test_policy.py`.

### Implementation for User Story 4

- [X] T042 [US4] Register a `PolicyError` handler in `app/main.py` that logs the problem and returns HTTP 503 with the `policy_invalid` body of `contracts/http-api.md`. Handle UTF-8 decoding errors as policy errors and preserve decimal digits when generating the policy version in `app/domain/policy.py` (FR-012, FR-013).

**Checkpoint**: all four user stories work on their own.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Documentation, study notes, and the checks required before a pull request.

- [X] T043 [P] Add design-note entries to `docs/design-notes.md` for: comparing the ratio by multiplication, reading the policy on every evaluation with a content-hash version, the masking formatter, and validation errors without input values (AGENTS.md section 8)
- [X] T044 [P] Write `notes/001-penjelasan.md` in Indonesian (gitignored): what was built and how the parts connect, key files and functions, trade-offs and production changes, 5 interview questions with short answers, and one small change for the humans to make by hand (AGENTS.md section 8)
- [ ] T045 Follow `quickstart.md` end to end (docker compose, migrations, dev server, the five checks) and fix anything that does not match. Also: time 20 submissions against the dev server and record that at least 19 answer within 2 seconds (spec SC-006); and ask the teammate to explain 5 retrieved sample records, recording whether each took under 1 minute (spec SC-003)
  - The local quickstart and 20-submission timing check passed on 2026-12-03.
  - The [initial review](https://github.com/FadalHakimAzizi/loan-agent-demo/pull/3#issuecomment-7468497068) met the time limit but did not meet the accuracy requirement. The retrieval response now places the latest outcome and its deciding rules above the evaluation history. An independent review with fresh records is pending.
- [X] T046 Run `uv run ruff check`, `uv run ruff format --check`, and `uv run pytest` (configured in `pyproject.toml`) with no AI service key set, and keep the real output for the pull request description (AGENTS.md section 4)
- [X] T047 Push the branch and confirm the workflow in `.github/workflows/ci.yml` passes on it
  - GitHub Actions [run 47142603544](https://github.com/FadalHakimAzizi/loan-agent-demo/actions/runs/47142603544) passed for commit `4ba519a`.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies. T002 comes before T003 and T004 (same file).
- **Foundational (Phase 2)**: depends on Setup and blocks every user story. T011 after T010, T013
  after T012, T016 after T014, T017 after T016, T018 after T017 and T009, T019 after T009.
- **User stories (Phases 3–6)**: each depends on Phase 2.
  - US2 reads applications created by US1's endpoint, so its tests need T033; its own code is
    separate.
  - US3's log scan runs the US1 and US2 endpoints, so T038 needs T033 and T036.
  - US4 uses the US1 endpoint and the evaluation step, so T041 needs T033.
- **Polish (Phase 7)**: after all stories.

### Within Each User Story

- Test tasks first, and they must fail before the implementation tasks.
- Domain modules (`money`, `dates`, `reasons`) before `rules`, then `repository` and `schemas`,
  then the use cases in `app/applications.py`, then the routes.

### Parallel Opportunities

- Setup: T005, T006, T007, and T008 together.
- Foundational: T010 and T012 together; T014 and T015 together.
- US1: all six test tasks (T020–T025) together; then T026, T027, and T028 together.
- US3: T037 alongside T038 (T038 is not marked [P] because it also edits `tests/conftest.py`).
- Polish: T043 and T044 together.

---

## Parallel Example: User Story 1

```text
# Write the tests together:
Task: "Write unit tests for money in tests/unit/test_money.py"
Task: "Write unit tests for dates in tests/unit/test_dates.py"
Task: "Write unit tests for the rules in tests/unit/test_rules.py"
Task: "Write unit tests for reasons in tests/unit/test_reasons.py"

# Then implement the independent domain modules together:
Task: "Implement money helpers in app/domain/money.py"
Task: "Implement date helpers in app/domain/dates.py"
Task: "Implement reasons in app/domain/reasons.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1: Setup.
2. Phase 2: Foundational (blocks everything).
3. Phase 3: User Story 1.
4. Stop and check User Story 1 on its own (submission plus the evaluation step).

### Incremental Delivery (matches PROMPTS.md: one `/speckit-implement` per story)

1. `/speckit-implement` for Setup and Foundational, then review.
2. `/speckit-implement` for User Story 1, then `/speckit-converge`.
3. Repeat for User Stories 2, 3, and 4.
4. Polish, then the session wrap-up and the pull request.

---

## Notes

- [P] tasks touch different files and have no unfinished dependency.
- The [Story] label maps a task to its user story for traceability.
- Commit after each task or logical group, with Conventional Commits.
- No task calls the AI service; no API key is needed.
- Feature 004 adds the `status` check constraint and access control for `GET /applications/{id}`;
  this feature does neither.
