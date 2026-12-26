# Contract: What This Feature Expects from the Credit Bureau (Feature 002)

Feature 002 owns the server. This page says what the client adapter in `app/agent/bureau.py` relies on.
If the server differs, only that file changes.

## Connection

| Setting | Meaning |
|---|---|
| `BUREAU_URL` not set | start `python -m mcp_bureau` and talk over stdio, no key |
| `BUREAU_URL` set | streamable HTTP, with `Authorization: Bearer <BUREAU_ACCESS_KEY>` when a key is set |
| `BUREAU_TIMEOUT_SECONDS` | wait per call and for connecting, 10 by default |

## Tools

Each takes `{"nik": string, "full_name": string}` and returns structured content with a `result` and,
when the result is not a success, a plain `message`.

| Tool | Success | Fields on success |
|---|---|---|
| `verify_identity` | `match`, `identity_mismatch` | none |
| `get_credit_report` | `found` | `report`: `thin_file` (bool), `credit_score` (300–850 or null), `credit_file_age_months`, `late_payments_24_months`, `worst_days_past_due_24_months`, `report_date` |
| `list_active_loans` | `found` | `loans`: list of `lender`, `outstanding_balance`, `monthly_installment`, `status` (`current`, `overdue`), `days_overdue`; `total_monthly_installments`; `highest_days_overdue` |

Other results (FR-007 of feature 002): `not_found`, `identity_mismatch`, `invalid_request`,
`unauthorized`, `temporarily_unavailable`. Money is whole rupiah as integers.

## Use in the policy

| Bureau answer | Credit information of feature 001 |
|---|---|
| `credit_score` | `credit_score` (rule R4); null for a thin file, so R4 is not evaluated |
| `highest_days_overdue` | `current_days_overdue` (rule R5) |
| `total_monthly_installments` | `existing_monthly_installments` (rule R3) |
