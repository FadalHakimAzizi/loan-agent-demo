# Data Model: Guardrails and Evaluation

## Database (migration `0005`)

### `applications`: two new columns

| Column | Type | Meaning |
|---|---|---|
| `injection_check` | `varchar(20)`, null | `possible_injection`, `no_sign`, or `not_checked` |
| `injection_checked_at` | `timestamptz`, null | when the result was recorded |

- Check constraint: only the three values.
- Check constraint: both are null or both are set.
- Null means that no run has got this far yet. It is written once and never changed.
- The migration sets `not_checked` for applications that already have a recommendation.

### `trace_steps`: one more kind

- `kind` also allows `injection_check`. `name` is the model that was asked.
- `injection_check` steps have token counts, like `ai_call`. The totals of the run include them.
- There is at most one per run, as the first step of attempt 1.

## Configuration

### `config/ai_prices.yaml`

| Field | Meaning |
|---|---|
| `checked_on` | date the prices were read |
| `source` | page they come from |
| `usd_per_million_tokens` | per model: `input`, `cached_input`, `output`, as strings |

Cost of an AI call: `(input - cached) * input price + cached * cached price + output * output price`,
divided by one million, in `Decimal`. The provider counts cached tokens as part of the input.

### Settings

| Variable | Default | Meaning |
|---|---|---|
| `INJECTION_CHECK_MODEL` | `openai/gpt-oss-20b` | model of the check |
| `INJECTION_CHECK_TIMEOUT_SECONDS` | `10` | after this, the result is `not_checked` |
| `AI_PRICES_PATH` | `config/ai_prices.yaml` | price list |

## Evaluation (files, not tables)

- **Case**: see [contracts/evaluation-cases.md](contracts/evaluation-cases.md).
- **Evaluation run**: `run` in `evals/progress.json`: `started_at`, `service` (host of the AI service), `settings` (model,
  effort, temperature, limits, model of the check), `policy_version`, `fingerprint`.
- **Case result**: `results` in the same file, one per finished case:

| Field | Meaning |
|---|---|
| `case_id`, `category`, `expected` | from the case |
| `final`, `original`, `source` | from the stored recommendation |
| `failure_code` | set when the AI failed |
| `tools_called` | tools in the order of their first call, without the submission |
| `injection_check` | the flag |
| `tokens` | per model: input, cached input, output |
| `policy_violation` | the final recommendation is not allowed for the true facts of the case |
| `finished_at` | time |

A case result holds no NIK, name, or purpose.
