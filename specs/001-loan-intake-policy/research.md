# Research: Loan Application Intake and Policy Evaluation

Phase 0 of the plan. Every library API was checked with Context7 before it was chosen (AGENTS.md
section 5, constitution principle VII). No item is left as NEEDS CLARIFICATION.

## Context7 library IDs used

| Library | Context7 ID | What was checked |
|---|---|---|
| uv | `/astral-sh/uv` | `uv init --bare`, `[dependency-groups]` dev group, `uv add --dev`, `uv sync`, `uv python pin 3.12` (`.python-version`) |
| setup-uv (GitHub Action) | `/astral-sh/setup-uv` | `python-version`, `enable-cache`, `uv run --frozen pytest` |
| FastAPI | `/websites/fastapi_tiangolo` | overriding the `RequestValidationError` handler; dependencies with `yield`; `TestClient` and `dependency_overrides`; a cached `get_settings()` with `@lru_cache` and overriding it in tests |
| Docker Compose | `/docker/compose` | `${VAR:?message}` interpolation for a required variable, with values read from the `.env` file next to the compose file |
| Pydantic | `/pydantic/pydantic` | `ConfigDict(extra="forbid")` and the `extra_forbidden` error; `Field` constraints; `field_validator` |
| pydantic-settings | `/pydantic/pydantic-settings` | `BaseSettings` with `SettingsConfigDict(env_file=".env")`; environment variables win over `.env` |
| SQLAlchemy 2 ORM | `/websites/sqlalchemy_en_20_orm` | `DeclarativeBase`, `Mapped`, `mapped_column`, `Numeric` with `Decimal`, UUID primary keys, one-to-many `relationship` |
| SQLAlchemy (dialects) | `/websites/sqlalchemy_en` | `postgresql+psycopg://` selects the sync psycopg 3 dialect; `Uuid`, `JSONB`, `CheckConstraint`, `UniqueConstraint`, naming conventions |
| SQLAlchemy 2.1 (official docs) | not indexed in Context7 (it serves 2.0) | uv installed 2.1.9, so the 2.1 migration notes at docs.sqlalchemy.org/en/21/changelog/migration_21.html were read directly: no change affects `DeclarativeBase`, `mapped_column`, `relationship(order_by=...)`, `Uuid`, `Numeric`, or `JSONB` as used here |
| psycopg 3 | `/psycopg/psycopg` | resolved as the driver; used only through SQLAlchemy |
| Alembic | `/websites/alembic_sqlalchemy_en` | `target_metadata` in `env.py`; `alembic.config.Config` plus `command.upgrade(cfg, "head")` from Python |
| pytest | `/websites/pytest_en_stable` | `[tool.pytest.ini_options]`, registering markers, `--strict-markers`, `addopts` |
| Ruff | `/astral-sh/ruff` | `[tool.ruff]` `line-length` and `target-version`; `[tool.ruff.lint] select` |
| PyYAML | `/yaml/pyyaml` | `yaml.safe_load` and catching `yaml.YAMLError` |
| Python standard library | `/websites/python_library` | `decimal` `quantize` and `localcontext`; `zoneinfo` needs `tzdata` on Windows; `logging.Filter` and `LogRecord` |
| GitHub Actions | `/websites/github_en_actions` | PostgreSQL service container with `pg_isready` health checks and port mapping |

## Decisions

### 1. Sync SQLAlchemy with psycopg 3

- **Decision**: SQLAlchemy 2 ORM in sync mode, URL `postgresql+psycopg://...`, one `Session` per
  request through a FastAPI dependency with `yield`.
- **Rationale**: the simplest model to explain (constitution IX). FastAPI runs sync endpoints in
  a thread pool, which is enough for demo traffic. psycopg 3 serves both sync and async under the
  same URL, so feature 003 can move to async later without changing the driver.
- **Alternatives considered**: async SQLAlchemy (more moving parts for no gain at this scale);
  psycopg2 (older driver, sync only).

### 2. Money with `Decimal`, compared without division

- **Decision**: amounts are whole rupiah. The API accepts and returns them as JSON integers and
  converts them to `Decimal` at the edge. The installment uses the equivalent annuity formula
  `P × r × (1 + r)^n / ((1 + r)^n − 1)`. Compute the numerator and denominator exactly and add a
  rupiah to the whole quotient when there is a remainder. For `r = 0`, do the same for `P / n`.
  Rule R3 compares `existing + installment <= max_ratio × income`, which needs no division.
  Use a 28-digit context for the ratio, store up to 28 fractional places, and show the percentage
  with 2 decimals rounded half up.
- **Rationale**: FR-004 (rounding up), FR-005 (compare the unrounded ratio), and FR-015 (one
  rounding step). Exact intermediates prevent a tiny remainder from vanishing before the ceiling
  is applied. Comparing by multiplication makes the rule decision exact.
- **Alternatives considered**: `float` (forbidden by constitution I); storing amounts as integer
  cents (rupiah has no practical sub-unit); comparing the rounded ratio (violates FR-005).

### 3. Policy file read on every evaluation

- **Decision**: `config/policy.yaml` is read with `yaml.safe_load` and validated by a Pydantic
  model on every evaluation. The policy version is `sha256:` followed by the first 12 hex digits
  of the SHA-256 of the validated values, serialized as canonical JSON with sorted keys. Decimal
  strings keep every significant digit regardless of the active decimal context. An optional
  `name` field in the file is a human label and is excluded from the hash.
- **Rationale**: changes take effect on the next evaluation with no restart and no code change
  (FR-012, SC-004), and the version always matches the values actually used. The file is tiny,
  so reading it costs nothing. An invalid file raises `PolicyError`, and no evaluation runs
  (FR-013).
- **Alternatives considered**: loading once at start-up (needs a restart for every change); a
  hand-maintained version number (easy to forget to bump); policy rows in the database (needs an
  editing tool, which is out of scope).

### 4. Evaluation results in relational tables

- **Decision**: three tables: `applications`, `evaluations`, and `rule_results` (seven rows per
  evaluation). Application creation and its first evaluation commit together. Later evaluations
  lock the application row before allocating their sequence. The code exposes insert and read
  operations for evaluations (FR-010). Migration `0002` widens the derived numeric columns while
  keeping the input bounds and existing migration history.
- **Rationale**: easy to query and to explain ("one row per rule"). Each rule row holds the
  compared value, the threshold, the result, and the reason (FR-006).
- **Alternatives considered**: one JSON column per evaluation (harder to query and to constrain);
  a database trigger that blocks updates (stronger, but extra complexity that the spec does not
  require for evaluations).

### 5. Credit information through an internal step only

- **Decision**: `app/applications.py` provides `evaluate_application(session, application_id,
  credit_info)`. It is a Python function, not an HTTP endpoint. The submission request model uses
  `extra="forbid"`, so a body that contains credit fields is rejected with an `extra_forbidden`
  error.
- **Rationale**: FR-008 and the clarification that applicants never supply credit facts. Tests
  call the function directly, and feature 003's agent will call it in the same process.
- **Alternatives considered**: an internal HTTP endpoint (needs its own protection; nothing calls
  it over HTTP yet).

### 6. Validation errors without input values

- **Decision**: a custom `RequestValidationError` handler returns
  `{"errors": [{"field": "...", "code": "...", "message": "..."}]}` with HTTP 422, built from
  `exc.errors()` but dropping the `input` and `ctx` values. Messages are in English. The console
  (feature 006) maps `code` values to Indonesian text.
- **Rationale**: FastAPI's default 422 body includes the submitted value, which would echo a
  malformed NIK (User Story 1 scenario 5, FR-017). Stable codes let feature 006 translate
  without parsing English text.
- **Alternatives considered**: the default handler (leaks input); translating every Pydantic
  message into Indonesian in the API (more code now; the console needs the mapping anyway).

### 7. Masking in a logging formatter

- **Decision**: `mask_text()` replaces every 16-digit run with its last 4 digits behind `*`, and
  every Indonesian mobile number (`08…`, `628…`, `+628…`, with optional spaces or dashes) the same
  way. `mask_nik()` is used for API responses. A `MaskingFormatter` (a `logging.Formatter`
  subclass) masks the whole formatted line, including tracebacks. FastAPI installs it during
  startup, after Uvicorn configures its own handlers. The formatter wraps the root and Uvicorn
  handlers and keeps their existing output formats.
- **Rationale**: masking the final text covers `msg`, `args`, and exception text in one place.
  A `logging.Filter` sees the record before the traceback is formatted, so it could miss
  identifiers inside exception messages.
- **Alternatives considered**: masking at each logging call (easy to forget); a `logging.Filter`
  (does not see the formatted traceback).

### 8. Dates in Western Indonesia Time

- **Decision**: the submission time is stored as `timestamptz`, and the application date is its
  calendar date in `Asia/Jakarta`, stored on the application. Age is counted in completed years.
  A birthday on 29 February counts as 1 March in non-leap years. The last installment date is the
  application date plus the tenor in months, with the day clamped to the last day of the month.
  `tzdata` is a dependency because Windows has no IANA time zone database.
- **Rationale**: the spec assumption (WIB) and the clarified age rule (minimum on the application
  date, maximum on the last installment date). Re-evaluations reuse the stored application date,
  so they stay deterministic (FR-014).
- **Alternatives considered**: `python-dateutil` for month arithmetic (an extra dependency for a
  ten-line function); treating 29 February as 28 February (also common; 1 March was chosen and is
  covered by a test).

### 9. Random application identifiers

- **Decision**: UUID version 4 primary keys.
- **Rationale**: 122 random bits are not guessable (FR-001). The console can show the first 8
  characters as a short identifier.
- **Alternatives considered**: sequential integers (guessable; rejected in clarification).

### 10. Rule reasons in Indonesian

- **Decision**: `app/domain/reasons.py` builds one reason per rule result, with small formatters:
  `Rp3.000.000` (dot as the thousands separator) and `46,20%` (comma as the decimal separator).
- **Rationale**: FR-006 and the clarification. Plain string formatting keeps it explainable and
  needs no localisation library.
- **Alternatives considered**: Babel (an extra dependency for two formats).

### 11. Test database

- **Decision**: unit tests in `tests/unit` touch no database. Tests in `tests/api` use
  `TEST_DATABASE_URL`. A session fixture runs `command.upgrade(cfg, "head")`, and every test
  truncates the tables afterwards. Locally, docker compose creates the test database with
  `tests/postgres-init.sql`. In CI, a PostgreSQL service container provides it.
- **Rationale**: the migrations themselves are tested, and the database is real PostgreSQL, so
  `NUMERIC` and UUID behave as in production. Truncating is simpler to explain than nested
  transactions.
- **Alternatives considered**: SQLite (different types and behaviour); testcontainers (needs
  Docker inside the test run and adds a dependency).

### 12. Tooling and CI

- **Decision**:
  - ruff with `line-length = 100`, `target-version = "py312"`, and lint rules `E`, `F`, `I`,
    `UP`, `B`, `SIM`;
  - pytest with `--strict-markers`, the `live` marker registered, and `-m "not live"` in
    `addopts`;
  - GitHub Actions runs on pull requests and on pushes to `main`. It sets up uv with
    `python-version: "3.12"` and `enable-cache: true`, runs `uv sync --locked`, `uv run ruff
    check`, `uv run ruff format --check`, and `uv run pytest`, with a `postgres:17` service.
- **Rationale**: the checks required before every pull request (constitution, AGENTS.md section
  4), run the same way locally and in CI.
- **Alternatives considered**: separate lint and test workflows (more files for no benefit);
  pre-commit hooks (optional later).

### 13. Local database credentials

- **Decision**: `docker-compose.yml` contains no password. It reads it with
  `POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD in .env}`, so compose stops with a
  clear message when the value is missing. `.env.example` holds the placeholder
  `POSTGRES_PASSWORD=change-me-local-only`, and `DATABASE_URL` and `TEST_DATABASE_URL` use the
  same value. The CI workflow sets a password directly in the job, because its PostgreSQL service
  container exists only for that job and is thrown away; it protects no data.
- **Rationale**: constitution principle IV forbids committing secrets. The repository is public,
  so even a local password belongs in the gitignored `.env`.
- **Host port**: the compose database listens on host port 5433 by default
  (`${POSTGRES_HOST_PORT:-5433}:5432`), because a PostgreSQL installed directly on a laptop
  usually takes 5432 and would answer instead of the container (found during implementation).
  CI keeps 5432, where nothing else runs.
- **Alternatives considered**: a hard-coded password in the compose file (committed to a public
  repository); Docker secrets (more setup than a local database needs).

### 14. Settings access

- **Decision**: `app/settings.py` provides `get_settings()`, decorated with `@lru_cache`, which
  returns one `Settings` instance. All code reads `get_settings().<field>`. Tests change a value
  with `monkeypatch.setenv(...)` followed by `get_settings.cache_clear()`, or by overriding the
  dependency in `app.dependency_overrides`.
- **Rationale**: the pattern FastAPI documents. Settings are read once, and tests can still point
  `POLICY_PATH` at a temporary file (User Story 4).
- **Alternatives considered**: a module-level `settings = Settings()` (hard to change in tests);
  reading `Settings()` on every call (rereads `.env` each time).

### 15. Controllable clock

- **Decision**: `app/clock.py` provides `get_now()`, which returns the current time in UTC.
  `submit_application(session, data, now)` takes the time as an argument, and the
  `POST /applications` route gets it with `Depends(get_now)`. Tests override `get_now` with the
  fixed time `2026-11-29T03:00:00Z`.
- **Rationale**: ages, the application date, and the "not in the future" check depend on the
  current date. With a fixed clock, a test such as "an applicant aged 30" keeps passing in later
  years (FR-014, SC-002).
- **Alternatives considered**: computing test birth dates from today's date (tests become harder
  to read and boundary cases drift); a time-freezing library (an extra dependency for one value).
