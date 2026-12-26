# Data Model: AI Recommendation Agent

Migration `0004_add_agent_runs`. All tables only grow, except that an `agent_runs` row is completed
once when its run ends.

## agent_runs

One review of one application (FR-016).

| Column | Type | Rules |
|---|---|---|
| `id` | uuid | primary key |
| `application_id` | uuid | foreign key, **unique**: a second run is impossible |
| `status` | varchar(12) | `in_progress`, `ended` |
| `model` | varchar(100) | model name at the start of the run |
| `started_at` | timestamptz | when the application left the queue |
| `ended_at` | timestamptz, null | set together with `ended_as` |
| `ended_as` | varchar(15), null | `submitted`, `failed`, `limit_reached` |
| `input_tokens`, `cached_input_tokens`, `output_tokens` | integer | 0 until the end, then the sum over the trace |

Check: `status = 'ended'` exactly when `ended_at` and `ended_as` are set.

`limit_reached` means the step limit or the time limit. Every other end without a submission is `failed`.

## trace_steps

| Column | Type | Rules |
|---|---|---|
| `run_id`, `sequence` | uuid, integer | primary key; the sequence starts at 1 and continues in the second attempt |
| `attempt` | integer | 1 or 2 |
| `kind` | varchar(20) | `ai_call`, `tool_call` |
| `name` | varchar(100) | the model for an AI call, the tool name for a tool call |
| `result` | varchar(40) | see below |
| `input`, `output` | jsonb | masked |
| `reasoning` | text, null | reasoning notes of the model, masked |
| `started_at` | timestamptz | |
| `duration_ms` | integer | 0 or more |
| `input_tokens`, `cached_input_tokens`, `output_tokens` | integer, null | set for every AI call, null for tool calls |

- The input of an AI call holds the messages added since the previous call and the number of earlier
  ones, which are already in the trace.
- Results of an AI call: `ok`, `cut_off`, `invalid_tool_call`, `connection_error`, `rate_limited`,
  `service_error`, `request_refused`, `time_limit`.
- Results of a tool call: `match`, `identity_mismatch`, `found`, `ok`, `accepted`, or a failure:
  `not_found`, `invalid_request`, `unauthorized`, `temporarily_unavailable`, `timeout`,
  `invalid_answer`, `invalid_input`, `unknown_tool`, `policy_unavailable`, `invalid_submission`,
  `time_limit`.

## recommendations

The outcome, at most one per application.

| Column | Type | Rules |
|---|---|---|
| `application_id` | uuid | primary key, foreign key |
| `run_id` | uuid, null | foreign key, unique; null when no run took place (usage limit) |
| `decision` | varchar(20) | `approve`, `reject`, `refer_to_human` |
| `source` | varchar(20) | `ai`, `replaced_by_system`, `system_fallback` |
| `original_decision` | varchar(20), null | what the AI submitted |
| `reasons` | jsonb | the AI's reasons: a list of `{"text", "cites"}`; empty for a fallback |
| `replacement_reason` | text, null | Indonesian, only for `replaced_by_system` |
| `failure_code` | varchar(30), null | only for `system_fallback` |
| `final_check_id` | uuid, null | foreign key to `evaluations`; the final check |
| `created_at` | timestamptz | |

Checks:

- `ai`: the decision equals the original decision, and there is a final check.
- `replaced_by_system`: the decision is `refer_to_human`, with an original decision, a replacement
  reason, and a final check.
- `system_fallback`: the decision is `refer_to_human`, with a failure code and no original decision.

So the database refuses an `approve` that does not come from a kept AI recommendation.

Failure codes: `usage_limit`, `ai_not_configured`, `connection_error`, `rate_limited`, `service_error`,
`request_refused`, `time_limit`, `step_limit`, `no_recommendation`, `policy_unavailable`,
`interrupted`, `internal_error`. Each has one Indonesian sentence in `app/domain/recommendation.py`.

## Existing tables

- `evaluations`: the final check is the row with an `identity_result` (feature 004). The agent's own
  policy evaluations are tool calls in the trace and are not stored here.
- `status_changes`: `submitted → in_review` by `system`; `in_review → pending_approval` by `agent`
  after a submission, otherwise by `system`; `submitted → pending_approval` by `system` when the usage
  limit is reached.

## Transactions

1. **Claim**: advisory lock, count, oldest waiting application, new run, status `in_review`.
2. **Each step**: one insert, committed at once, so the trace survives a crash.
3. **Finish**: lock the application, stop if the run already ended; final check, recommendation, run
   totals, and status `pending_approval`, all or nothing.
