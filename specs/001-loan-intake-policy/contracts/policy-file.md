# Contract: Policy File (`config/policy.yaml`)

The written policy (FR-012). Maintainers edit this file; no code change is needed. The file is
read and validated on every evaluation.

## Format

```yaml
name: "Demo Lending policy, initial demo values"   # optional label, not part of the version
min_age: 21                        # R1, completed years on the application date
max_age_at_last_installment: 55    # R1, completed years on the date the last installment is due
min_monthly_income: 3000000        # R2, whole rupiah
max_debt_service_ratio: "0.40"     # R3, a fraction written as a string (0.40 = 40%)
min_credit_score: 600              # R4, on the 300–850 scale
max_current_days_overdue: 30       # R5, days
min_amount: 1000000                # R6, whole rupiah
max_amount: 50000000               # R6, whole rupiah
min_tenor_months: 3                # R7
max_tenor_months: 24               # R7
monthly_interest_rate: "0.015"     # pricing, a fraction written as a string (0.015 = 1.5% a month)
```

Decimal values are written as strings so YAML never turns them into floats.

## Validation (FR-013)

The policy is refused, and no evaluation runs, when any of these is true:

- the file is missing, cannot be read as UTF-8, or contains invalid YAML;
- a field is missing, unknown, or has the wrong type;
- `min_age > max_age_at_last_installment`, `min_amount > max_amount`, or
  `min_tenor_months > max_tenor_months`;
- an amount, age, tenor, or day count is negative;
- `max_debt_service_ratio` is not between 0 and 1, or `monthly_interest_rate` is not between 0
  and 1 (0 is allowed);
- `min_credit_score` is outside 300–850.

The error names the field and the problem, and is logged. The HTTP API answers 503
(see [http-api.md](http-api.md)).

## Version

`sha256:` followed by the first 12 hex digits of the SHA-256 of the validated values as canonical
JSON with sorted keys and decimals as strings. Trailing fractional zeros are dropped, and all
other decimal digits are kept. Editing a comment or the `name` keeps the version. Editing a
policy value changes it. The version is stored with every evaluation.
