# Data Model: Credit Bureau over MCP

## CreditProfile

| Field | Type and constraints |
|---|---|
| `nik` | String with exactly 16 ASCII digits beginning with `00`, unique across profiles |
| `registered_name` | Synthetic name. Its normalized value must be nonempty |
| `category` | `strong_history`, `thin_file`, `past_delinquency`, `current_delinquency`, `high_existing_debt`, `borderline`, `temporarily_unavailable`, or `slow_answer` |
| `report` | Credit report snapshot. Dates and values are fixed in the fixture |
| `active_loans` | Zero to five active-loan entries in fixture order |
| `delay_seconds` | Absent for regular lookups. Exactly 11 in the reserved slow profile |

Normalize names by applying Unicode case folding and removing Unicode punctuation. Trim leading
and trailing whitespace and replace each internal run of whitespace with a single space. Compare
the resulting strings exactly. A name that becomes empty fails validation.

## CreditReport

| Field | Type and constraints |
|---|---|
| `score` | Integer 300–850 for a regular file. Null for a thin file |
| `thin_file` | Boolean. A thin file has no score and all three history counts are zero |
| `file_age_months` | Nonnegative integer |
| `late_payments_24m` | Nonnegative integer for the fixture's preceding 24 months |
| `worst_delinquency_days_24m` | Nonnegative integer for that same period |
| `report_date` | ISO calendar date recorded in the fixture |

## ActiveLoan

| Field | Type and constraints |
|---|---|
| `lender` | Nonempty synthetic lender name |
| `outstanding_balance_rp` | Nonnegative whole rupiah |
| `monthly_installment_rp` | Nonnegative whole rupiah |
| `status` | `current` or `overdue` |
| `current_days_overdue` | Zero for a current loan. An integer from 1 to 2,147,483,647 inclusive for an overdue loan |

## ActiveLoanList

| Field | Type and constraints |
|---|---|
| `loans` | The profile's active loans in fixture order |
| `total_monthly_installments_rp` | Whole rupiah summed with `Decimal`. Zero for an empty list. Must fit the lending application's existing installment range |
| `max_current_days_overdue` | Maximum of the loans' current overdue days, from 0 to 2,147,483,647 inclusive. Zero for an empty list |

The highest current days overdue feeds 001's R5. The upper bound fits the PostgreSQL integer
used by 001. The credit report holds historical worst delinquency separately.

## Fixture categories and catalog

- 8 strong-history profiles, 4 thin files, 4 past delinquency, 4 current delinquency, 4 high
  existing debt, 4 borderline cases, 1 temporarily unavailable profile, and 1 slow profile.
- Past delinquency has a historical worst above 30 days and zero current overdue days.
  Current delinquency has an active loan more than 30 days overdue. High existing debt
  has monthly installments totaling at least Rp4,000,000.
- Borderline entries include score 599 and 600 and current overdue days 30 and 31.
- Store at least 3 mismatch cases as an existing synthetic NIK paired with a different
  synthetic name. These cases do not add duplicate profiles.
- `catalog.json` maps scenario names to entries with `nik`, `full_name`, `category`, and
  `expected`. Each `expected` object contains the full result for each of the three tools.
  The slow scenario also declares `delay_seconds`. Only the server fixture is read at runtime.

## Lookup results and logging

Use the result types in [MCP tool contracts](contracts/mcp-tools.md) and the HTTP boundary in
[Transport contracts](contracts/transports.md). A log entry contains the capability or `http`
for a transport refusal, the last four digits of a well-formed NIK or null, the result type,
UTC time, and duration in milliseconds. Refusals always use null for the NIK. Tool results and
logs never contain a registered name.
