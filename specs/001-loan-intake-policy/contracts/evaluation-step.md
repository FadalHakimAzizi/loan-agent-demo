# Contract: Internal Evaluation Step

The only way credit information enters an evaluation (FR-008). It is a Python function in
`app/applications.py`, not an HTTP endpoint. Tests call it now; the agent of feature 003 calls it
later.

## Interface

```text
evaluate_application(session, application_id, credit_info) -> EvaluationResult
```

| Argument | Meaning |
|---|---|
| `session` | An open database session; the function commits its own insert |
| `application_id` | UUID of a stored application |
| `credit_info` | A `CreditInfo` value, or `None` to evaluate without credit information |

`CreditInfo`:

| Field | Type | Rule |
|---|---|---|
| `credit_score` | integer or `None` | 300–850 when present; `None` means a thin file |
| `current_days_overdue` | integer or `None` | 0–2,147,483,647 when present |
| `existing_monthly_installments` | `Decimal` or `None` | 0–999,999,999,999,999 whole rupiah when present |
| `source` | `"test"` or `"bureau"` | Where the facts came from |

## Behaviour

1. Load the application. If it does not exist, raise `ApplicationNotFound`.
2. Load and validate the current policy. If it is invalid, raise `PolicyError`; nothing is
   stored.
3. Run the pure `evaluate()` with the stored application, its stored `application_date`, the
   credit information, and the policy.
4. Insert a new evaluation with the next `sequence` and its seven rule results. Lock the
   application row while allocating that sequence so simultaneous evaluations each append once.
   Earlier evaluations stay as recorded.
5. Return the result.

The same inputs and policy version always give the same calculations and rule results (FR-014).

## Errors

| Error | When |
|---|---|
| `ApplicationNotFound` | No application with that identifier |
| `PolicyError` | The policy file is missing, not valid YAML, or fails validation |
| `pydantic.ValidationError` | `credit_info` breaks its rules (for example, a score of 900) |
