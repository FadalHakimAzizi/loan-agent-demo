# Quickstart: Loan Application Intake and Policy Evaluation

How to run the feature and check that it works. Request and response formats are in
[contracts/http-api.md](contracts/http-api.md); tables are in [data-model.md](data-model.md).

## Prerequisites

- uv, with Python 3.12 (`uv python install 3.12` if needed)
- Docker with docker compose
- No AI service key is needed for this feature

## Setup

```bash
cp .env.example .env            # First setup only. PowerShell: Copy-Item .env.example .env
                                # then set POSTGRES_PASSWORD in .env (and the same value in both URLs)
docker compose up -d            # PostgreSQL 17, plus the test database on first start;
                                # stops with a clear message if POSTGRES_PASSWORD is not set
uv sync --locked                # installs the locked project and dev dependencies
uv run alembic upgrade head     # creates the tables
uv run fastapi dev app/main.py  # http://127.0.0.1:8000, interactive docs at /docs
```

If the FastAPI CLI reports a character encoding error in Windows PowerShell, set
`$env:PYTHONUTF8 = "1"` before starting it.

## Check the main flow

1. Submit an application:

   ```bash
   curl -s -X POST http://127.0.0.1:8000/applications \
     -H "Content-Type: application/json" \
     -d '{"full_name":"Budi Santoso","nik":"0012345678901234","birth_date":"1996-05-14","monthly_income":10000000,"requested_amount":20000000,"tenor_months":12,"purpose":"Modal usaha warung"}'
   ```

   PowerShell:

   ```powershell
   $body = '{"full_name":"Budi Santoso","nik":"0012345678901234","birth_date":"1996-05-14","monthly_income":10000000,"requested_amount":20000000,"tenor_months":12,"purpose":"Modal usaha warung"}'
   Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/applications -ContentType "application/json" -Body $body
   ```

   Expected: `201`, outcome `incomplete`, R1, R2, R6, and R7 `pass`, R3, R4, and R5
   `not_evaluated`, installment `1833600` (User Story 1, scenario 1).

2. Retrieve it with `GET /applications/{id}`. The response shows `nik_masked` as
   `************1234`, an `incomplete` summary with R3–R5 in `latest_evaluation.deciding_rules`,
   and one evaluation with all seven rules (User Story 2).

3. Send the same body with `"nik":"001234567890123"`. Expected: `422` with
   `{"field":"nik","code":"nik_format",...}`, the NIK does not appear in the response, and
   nothing is stored (User Story 1, scenario 5).

4. Send a body with an extra `"credit_score": 850`. Expected: `422` with `extra_forbidden` for
   `credit_score` (Edge Cases).

5. Run `uv run pytest tests/api/test_policy_changes.py::test_policy_edit_changes_only_new_evaluations`.
   The test changes `max_debt_service_ratio` in a temporary policy file and reevaluates the
   application. Earlier evaluations keep their original results and the new one records a new
   `policy_version` (User Story 4).

## Run the checks

```bash
uv run ruff check
uv run ruff format --check
uv run pytest
```

Expected: all three pass with no AI service key set. `pytest` runs the unit tests (no database)
and the API tests (against the test database from docker compose). Tests marked `live` are
skipped by default.

## What the tests cover

| Spec item | Covered by |
|---|---|
| SC-001: seven rule results per evaluation | API tests on submission and on the evaluation step |
| SC-002: installment and ratio match a reference table (20 or more cases, every boundary) | Parametrised unit tests on `app/domain/money.py` and `app/domain/rules.py` |
| SC-004: a policy change takes effect, earlier evaluations unchanged | API test that edits a temporary policy file |
| SC-005: no full NIK or phone number in logs | Session-wide scan of formatted logs, plus API and traceback masking tests |
| FR-013: an invalid policy is never used | Unit tests for every validation rule, and an API test for the 503 |
| FR-014: deterministic evaluation | Unit test that evaluates the same inputs twice |
