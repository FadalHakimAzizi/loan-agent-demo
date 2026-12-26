# Contract: How This Feature Uses the Credit Bureau (Feature 002)

The tools, result types, and fields are defined by feature 002 in
[mcp-tools.md](../../002-credit-bureau-mcp/contracts/mcp-tools.md) and
[transports.md](../../002-credit-bureau-mcp/contracts/transports.md). This feature uses its client
(`app/agent/bureau_client.py`) and adds `app/agent/bureau.py`, which turns the bureau into tools of the
agent.

## Settings

| Setting | Meaning |
|---|---|
| `BUREAU_URL` not set | start `python -m mcp_bureau` and talk over stdio, no key |
| `BUREAU_URL` set | streamable HTTP with `BUREAU_ACCESS_KEY` as the bearer key |
| `BUREAU_TIMEOUT_SECONDS` | wait per call and for connecting, 10 by default |

## Bureau answers as tool results

| From the client | Tool result | Counts as an answer |
|---|---|---|
| `match` | `match` | yes |
| `found` | `found` with the fields of `data` | yes |
| `identity_mismatch` | `identity_mismatch` | only for `verify_identity` |
| `not_found`, `invalid_request`, `temporarily_unavailable` | the same | no |
| `BureauDeadlineExceeded` | `timeout` | no |
| `BureauAuthorizationError` | `unauthorized` | no |
| `BureauInvalidResponse` | `invalid_answer` | no |
| any other `BureauClientError`, or no connection | `temporarily_unavailable` | no |

## Use in the policy

| Bureau field | Credit information of feature 001 |
|---|---|
| `score` | `credit_score` (rule R4); null for a thin file, so R4 is not evaluated |
| `max_current_days_overdue` | `current_days_overdue` (rule R5) |
| `total_monthly_installments_rp` | `existing_monthly_installments` (rule R3) |
