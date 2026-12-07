# Contract: HTTP API

Two endpoints. Money amounts are JSON integers in whole rupiah. The ratio is a string with two
decimals. Field names are snake_case. Errors never contain submitted values.

## `POST /applications`

Submit an application. Credit information is not accepted here.

### Request body

```json
{
  "full_name": "Budi Santoso",
  "nik": "0012345678901234",
  "birth_date": "1996-05-14",
  "monthly_income": 10000000,
  "requested_amount": 20000000,
  "tenor_months": 12,
  "purpose": "Modal usaha warung"
}
```

| Field | Type | Rule |
|---|---|---|
| `full_name` | string | 1–100 characters after trimming |
| `nik` | string | Exactly 16 digits starting with `00` |
| `birth_date` | string (`YYYY-MM-DD`) | A real date, not in the future |
| `monthly_income` | integer | 0 to 999,999,999,999,999 |
| `requested_amount` | integer | 1 to 999,999,999,999,999 |
| `tenor_months` | integer | 1 to 600 |
| `purpose` | string | 1–500 characters |

Any other field, including `credit_score`, `current_days_overdue`, or
`existing_monthly_installments`, makes the request invalid.

### `201 Created`

```json
{
  "id": "3f2b8c1e-6a4d-4f0e-9b7a-2c5d8e1f0a93",
  "status": "submitted",
  "application_date": "2026-11-29",
  "evaluation": {
    "sequence": 1,
    "policy_version": "sha256:9a1c2e4b7d01",
    "installment": 1833600,
    "debt_service_ratio_percent": null,
    "outcome": "incomplete",
    "rules": [
      {
        "rule": "R1",
        "result": "pass",
        "compared": {"age_at_application": 30, "age_at_last_installment": 31},
        "threshold": {"min_age": 21, "max_age": 55},
        "reason": "Usia 30 tahun saat pengajuan dan 31 tahun saat cicilan terakhir, dalam batas 21–55 tahun."
      }
    ]
  }
}
```

The `rules` list always has seven entries, R1 to R7. The example shows one. The numbers are
illustrative; the tests use a hand-prepared reference table.

### `422 Unprocessable Content`

```json
{
  "errors": [
    {"field": "nik", "code": "nik_format", "message": "NIK must be 16 digits starting with 00."},
    {"field": "credit_score", "code": "extra_forbidden", "message": "Extra inputs are not permitted"}
  ]
}
```

- One entry per invalid field. The submitted value is never echoed.
- `code` is stable; the console (feature 006) maps it to Indonesian text.
- Nothing is stored.

### `503 Service Unavailable`

Returned when the policy file is invalid or cannot be read (FR-013). Nothing is stored.

```json
{"errors": [{"field": null, "code": "policy_invalid", "message": "The lending policy is invalid; see the server log."}]}
```

## `GET /applications/{id}`

Return an application with all its evaluations in sequence order, oldest first. The response
includes only the last four digits of the NIK. NIKs and phone numbers in the name and purpose
are masked for display while the stored application keeps the submitted text.

The `latest_evaluation` block at the top contains the evaluation with the highest sequence
number. Its `deciding_rules` list includes failed rules for a `failed` outcome or unevaluated
rules for an `incomplete` outcome. Each item contains the rule, its result, and its reason
from the stored evaluation. The list is empty for a `passed` outcome. The summary is null
if the application has no evaluations.

### `200 OK`

```json
{
  "id": "3f2b8c1e-6a4d-4f0e-9b7a-2c5d8e1f0a93",
  "status": "submitted",
  "latest_evaluation": {
    "sequence": 1,
    "outcome": "incomplete",
    "deciding_rules": [
      {"rule": "R3", "result": "not_evaluated", "reason": "Total cicilan berjalan belum tersedia."},
      {"rule": "R4", "result": "not_evaluated", "reason": "Skor kredit belum tersedia."},
      {"rule": "R5", "result": "not_evaluated", "reason": "Hari tunggakan berjalan belum tersedia."}
    ]
  },
  "full_name": "Budi Santoso",
  "nik_masked": "************1234",
  "birth_date": "1996-05-14",
  "monthly_income": 10000000,
  "requested_amount": 20000000,
  "tenor_months": 12,
  "purpose": "Modal usaha warung",
  "submitted_at": "2026-11-29T03:15:00Z",
  "application_date": "2026-11-29",
  "evaluations": [
    {
      "sequence": 1,
      "evaluated_at": "2026-11-29T03:15:00Z",
      "policy_version": "sha256:9a1c2e4b7d01",
      "installment": 1833600,
      "debt_service_ratio_percent": null,
      "credit": null,
      "outcome": "incomplete",
      "rules": ["... seven entries as above ..."]
    }
  ]
}
```

When credit information was used, `credit` contains the available facts and their source, for
example `{"credit_score": 720, "current_days_overdue": 0, "existing_monthly_installments": 0, "source": "test"}`.
Individual facts can be null. The ratio is calculated when existing installments are known and
income is positive. `debt_service_ratio_percent` is then a string with two decimals, such as
`"18.34"` for a stored fraction of `0.18336`. Otherwise the ratio is null.

### `404 Not Found`

Returned for an identifier that does not exist, and for any value that is not a UUID. The body
does not say which of the two it was.

```json
{"errors": [{"field": null, "code": "not_found", "message": "Application not found."}]}
```

## Access

No authentication in this feature (spec Assumptions). Feature 004 FR-013 later requires an
officer identity and key for the full details returned by `GET /applications/{id}`.
