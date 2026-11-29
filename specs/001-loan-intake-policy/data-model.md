# Data Model: Loan Application Intake and Policy Evaluation

Phase 1 of the plan. Money is `Decimal` in Python and `NUMERIC` in PostgreSQL, in whole rupiah
unless stated otherwise. Spec references are in brackets.

## Tables

### `applications`

One row per accepted submission [FR-001, FR-009].

| Column | Type | Rules |
|---|---|---|
| `id` | `UUID`, primary key | Random version 4 UUID, created by the application [FR-001] |
| `full_name` | `VARCHAR(100)` | Required, 1–100 characters after trimming [FR-002] |
| `nik` | `CHAR(16)` | Exactly 16 digits starting with `00`; check constraint `nik ~ '^00[0-9]{14}$'` [FR-003]. Stored in full, never returned or logged in full [FR-011, FR-017] |
| `birth_date` | `DATE` | A real date, not after the application date [FR-002] |
| `monthly_income` | `NUMERIC(15,0)` | Whole rupiah, from 0 to 999,999,999,999,999 [FR-002]; the upper bound matches the column, so larger values are rejected with 422 instead of failing in the database |
| `requested_amount` | `NUMERIC(15,0)` | Whole rupiah, from 1 to 999,999,999,999,999 [FR-002] |
| `tenor_months` | `INTEGER` | From 1 to 600 months [FR-002] |
| `purpose` | `VARCHAR(500)` | Required, stored as written; no rule reads it [FR-016] |
| `status` | `VARCHAR(30)` | `submitted` in this feature; later features add values (see State) |
| `submitted_at` | `TIMESTAMPTZ` | Time the submission was accepted |
| `application_date` | `DATE` | Calendar date of `submitted_at` in `Asia/Jakarta`; reused by every evaluation [FR-014] |

### `evaluations`

One row per run of the policy for an application. Append-only [FR-010].

| Column | Type | Rules |
|---|---|---|
| `id` | `UUID`, primary key | Random |
| `application_id` | `UUID`, foreign key to `applications.id` | Indexed |
| `sequence` | `INTEGER` | 1 for the evaluation at submission, then 2, 3, …; unique together with `application_id` |
| `evaluated_at` | `TIMESTAMPTZ` | When the evaluation ran |
| `policy_version` | `VARCHAR(40)` | `sha256:` plus 12 hex digits [FR-012] |
| `monthly_interest_rate` | `NUMERIC` | The policy rate used, recorded without rounding |
| `installment` | `NUMERIC(16,0)` | Annuity installment rounded up to the rupiah [FR-004]. A one-month application at the highest supported rate can produce an installment up to twice the principal. |
| `debt_service_ratio` | `NUMERIC(44,28)`, nullable | `(existing + installment) / income`. Allows 16 integer digits for low positive incomes. Null when existing installments are unknown or income is 0 [FR-005]. |
| `credit_score` | `INTEGER`, nullable | 300–850 when present [FR-008] |
| `current_days_overdue` | `INTEGER`, nullable | 0–2,147,483,647 when present |
| `existing_monthly_installments` | `NUMERIC(15,0)`, nullable | 0–999,999,999,999,999 whole rupiah when present |
| `credit_source` | `VARCHAR(20)`, nullable | `test` or `bureau`; null when no credit information was used |
| `outcome` | `VARCHAR(12)` | `passed`, `failed`, or `incomplete` [FR-007] |

### `rule_results`

Exactly seven rows per evaluation [FR-006, SC-001].

| Column | Type | Rules |
|---|---|---|
| `evaluation_id` | `UUID`, foreign key to `evaluations.id` | Primary key part 1 |
| `rule_code` | `VARCHAR(2)` | `R1`–`R7`; primary key part 2, so one result per rule per evaluation |
| `result` | `VARCHAR(14)` | `pass`, `fail`, or `not_evaluated` |
| `compared` | `JSONB` | The values compared, as strings for decimals, for example `{"age_at_application": 30, "age_at_last_installment": 31}`; `null` values when not evaluated |
| `threshold` | `JSONB` | The policy values used, for example `{"min_age": 21, "max_age": 55}` |
| `reason` | `TEXT` | Plain reason in Indonesian, with Indonesian number format [FR-006] |

## Domain objects (no database)

| Object | Fields | Notes |
|---|---|---|
| `ApplicationInput` | full_name, nik, birth_date, monthly_income, requested_amount, tenor_months, purpose | Built from the validated request |
| `CreditInfo` | credit_score (optional), current_days_overdue (optional), existing_monthly_installments (optional), source | Accepted only by the internal evaluation step [FR-008] |
| `Policy` | name (optional), min_age, max_age_at_last_installment, min_monthly_income, max_debt_service_ratio, min_credit_score, max_current_days_overdue, min_amount, max_amount, min_tenor_months, max_tenor_months, monthly_interest_rate | Validated as in [contracts/policy-file.md](contracts/policy-file.md) |
| `RuleResult` | rule_code, result, compared, threshold, reason | One per rule |
| `EvaluationResult` | policy_version, monthly_interest_rate, installment, debt_service_ratio, credit_info, rule_results (7), outcome | Returned by the pure `evaluate()` function |

## Rules and the data they need

| Rule | Needs | When the data is missing |
|---|---|---|
| R1 Applicant age | birth date, application date, tenor | Never missing |
| R2 Minimum monthly income | monthly income | Never missing |
| R3 Maximum debt-service ratio | income, installment, existing monthly installments | `not_evaluated`, except income = 0, which always fails [FR-008, Edge Cases] |
| R4 Minimum credit score | credit score | `not_evaluated` (thin file or no credit information) |
| R5 No current delinquency over 30 days | current days overdue | `not_evaluated` |
| R6 Loan amount limits | requested amount | Never missing |
| R7 Tenor limits | tenor | Never missing |

Overall outcome [FR-007]: `failed` if any rule fails; otherwise `incomplete` if any rule is
`not_evaluated`; otherwise `passed`.

## State

`applications.status` values across the project (feature 004 holds the full transition table):

| Value | Introduced by |
|---|---|
| `submitted` | this feature (the only value it writes) |
| `in_review`, `pending_approval` | feature 003 |
| `approved`, `rejected`, `disbursed` | feature 004 |

This feature adds no check constraint on `status`. Feature 004 adds it together with the
transition rules.

## Validation summary

| Requirement | Where it is enforced |
|---|---|
| Field formats and limits [FR-002, FR-003] | Pydantic request model (422), and database check constraints as a second line |
| No credit fields in a submission [FR-008] | `extra="forbid"` on the request model |
| Credit information values (score 300–850, non-negative values) | `CreditInfo` model in the evaluation step |
| Policy values [FR-013] | `Policy` model on every load; an invalid policy blocks evaluation |
| Append-only evaluations [FR-010] | Only insert and read functions exist in `app/db/repository.py` |
