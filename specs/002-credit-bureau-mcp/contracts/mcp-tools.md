# Contract: MCP bureau tools

## Discovery and input

MCP discovery returns these three tools in a stable order.

| Tool | Purpose |
|---|---|
| `verify_identity` | Check that the supplied name matches the NIK |
| `get_credit_report` | Retrieve the credit report snapshot after matching identity |
| `list_active_loans` | Retrieve active loans and their aggregate amounts after matching identity |

Each input schema is an object with two required strings, `nik` and `full_name`, and
`additionalProperties: false`. A known tool with a missing, malformed, or unexpected
argument returns `invalid_request` with a safe explanation. Names may be normalized only
as documented in the [data model](../data-model.md).

## Results

Read the SDK's structured result. Every result is an object containing `result` and a plain
`message`. The message never repeats supplied or registered data. Successful report and loan
lookups also include a `data` object.

| Result | When | Data |
|---|---|---|
| `match` | Identity verification succeeded | Absent |
| `found` | A report or loan lookup completed | Report snapshot or active-loan list and aggregate fields |
| `not_found` | A valid NIK has no profile | Absent |
| `identity_mismatch` | The profile exists but the name does not match | Absent |
| `invalid_request` | The tool arguments failed validation | Absent |
| `temporarily_unavailable` | The reserved unavailable profile was requested with matching identity | Absent |

An HTTP authorization refusal has result `unauthorized` at the transport boundary.
An MCP protocol error, such as an unknown tool, is handled through the SDK.

### Data fields on `found`

| Tool | Fields inside `data` |
|---|---|
| `get_credit_report` | `score`, `thin_file`, `file_age_months`, `late_payments_24m`, `worst_delinquency_days_24m`, `report_date` |
| `list_active_loans` | `loans`, `total_monthly_installments_rp`, `max_current_days_overdue` |

Each item in `data.loans` has `lender`, `outstanding_balance_rp`, `monthly_installment_rp`,
`status`, and `current_days_overdue`. Rupiah amounts are JSON integers. A thin file has
`data.score: null`. See the [data model](../data-model.md) for the field constraints.

The lending adapter can pass `data.score` to `credit_score`, `data.max_current_days_overdue`
to `current_days_overdue`, and `data.total_monthly_installments_rp` to
`existing_monthly_installments` using `Decimal` for the policy calculation.

## Resolution order

Validate input, look up the NIK, and compare the normalized name. Once identity matches, check
the reserved fixture behavior and then return the requested result. The slow profile waits
before returning its regular result. Validation failures, mismatches, and timeout errors
publish neither the registered name nor any credit data.

Feature 003 calls the adapter with the active application's identity. It passes determined
credit facts back to the policy evaluation and maps bureau failures to failed agent tool
results. Its Groq-facing tools do not accept NIK or name from the model.
