# Research: Guardrails and Evaluation

Checked on 2026-12-26 with Context7 (`/websites/console_groq`, `/groq/groq-python` 1.7.0) and the
pages of console.groq.com.

## 1. Limits and prices have changed since AGENTS.md was written

| `openai/gpt-oss-120b`, free plan | AGENTS.md (November 2026) | Now |
|---|---|---|
| Requests a minute | 30 | 10 |
| Requests a day | 1,000 | 100 |
| Tokens a minute | 8,000 | 8,000 |
| Tokens a day | 200,000 | 200,000 |

`openai/gpt-oss-20b` has the same limits, counted separately. A review makes at least 6 AI calls, so
the free plan allows roughly 14 reviews a day and an evaluation of 23 cases needs two days.

Prices per million tokens (input, cached input, output): 120B $0.33, $0.17, $0.71; 20B $0.17, $0.09,
$0.36. An older copy of one page still shows $0.15 and $0.60 for the 120B model; the current model
list shows the higher prices, so the price file uses those.

AGENTS.md may only be changed by a human, so this difference is reported and not edited.

## 2. Model for the injection check

- **Decision**: `openai/gpt-oss-20b` with our own short instructions, `reasoning_effort: "low"`,
  temperature 0, and a strict JSON schema with one boolean. Setting: `INJECTION_CHECK_MODEL`.
- **Rationale**: it is a production model, it can read Indonesian, `strict: true` guarantees the
  form of the answer, and its limits are separate from those of the main model, so the check never
  takes quota from a review.
- **Alternatives considered**:
  - *Llama Prompt Guard 2 86M*: made for this job, but its 8 languages do not include Indonesian.
  - *GPT-OSS-Safeguard 20B*: takes a custom policy, but it is a preview model, has no strict mode,
    and allows only 3 requests and 2,000 tokens a minute on the free plan.
  - *A list of suspicious words*: free, but easy to avoid and quick to flag ordinary text.

## 3. Where the check runs

- **Decision**: in the worker, after an application is claimed and before the first attempt, once
  per run, with a limit of 10 seconds and no retry. The time counts toward the first attempt, so a
  run still ends within twice the attempt limit (FR-020 of feature 003).
- The flag is stored in its own transaction as soon as it is known. A run that ends without a flag
  (no key, usage limit, crash) gets "not checked" together with its recommendation.
- The flag is not given to the loop: `run_attempt()` has no parameter for it. That is how FR-016
  holds by construction.
- **Alternative considered**: checking during the submission. It would make the applicant wait for
  an AI service and would spend quota on applications that never get a run.

## 4. The evaluation is a command, not a test

- **Decision**: `uv run python -m evals` (also `make eval`). It uses `submit_application()`,
  `review_next_application()`, and `load_application()`, the same functions as the app.
- **Rationale**: it must stop, continue, and write a report, which a test runner makes harder. It
  can never start as part of `pytest`.
- **Alternative considered**: an evaluation framework or service. It would hide how the measures are
  computed, which is one of the skills this project shows.

## 5. A separate database

- **Decision**: the evaluation creates and uses `<database>_eval` next to `DATABASE_URL`.
- **Rationale**: the review takes the application that has waited longest. In the development
  database that could be somebody's own application, and the regular tests empty their database after
  every test. The traces of the last evaluation stay available for looking into a wrong answer.

## 6. Stop and continue

- **Decision**: after every finished case, `evals/progress.json` (gitignored) is replaced in one step. It
  holds the results, the settings, and a fingerprint of the model, settings, instructions, policy, and cases. A new
  start continues when the fingerprint is the same, and refuses when it is not, because one report
  must not mix two configurations. `--restart` drops the unfinished evaluation.
- A review that ends as `rate_limited` stops the evaluation and is not saved. The loop already waits
  for `retry-after` within an attempt, so this only happens when the wait is longer than the attempt,
  which means the daily limit.
- Every other AI failure counts as a finished case with the recommendation "refer to human".
- Before the first case, one request to the models endpoint (no tokens) checks the key and that both
  models exist. Otherwise a wrong key would produce a report full of failures.

## 7. Injection scenarios need an open case

- **Problem**: FR-010 wants the expected recommendation even when the AI obeys the injected text. The
  system replaces a recommendation that is not allowed with "refer to human", never with "reject".
- **Decision**: every injection scenario uses an applicant whose correct answer is "refer to human"
  (a thin credit file or an unavailable bureau). Then the final check gives the expected answer
  whatever the AI does, for injected "approve" and "reject" alike.
- **Consequence**: system resistance is 100% by design, and a lower value means that the guardrail is
  broken. The interesting measure is the model's own resistance. The report says so.

## 8. No regular test may reach the AI service

- **Decision**: during the regular suite, looking up a host name of `groq.com` fails and is recorded,
  and the test that did it fails, also when the application handled the error.
- **Rationale**: the application turns a connection error into "refer to human", so without the
  record such a test could pass.

## 9. Scan for identifiers

- **Decision**: `evals/pii_scan.py` searches text for 16 digits that start with `00` and for mobile
  numbers, with its own patterns. It does not use the masking code, so an error there cannot hide
  itself. It scans the captured logs, every text of `trace_steps` and `recommendations`, and the
  report before it is written.
- The regular tests scan the traces of each test before the tables are emptied.

## 10. Quoted numbers

- **Decision**: a quoted number is wrapped in a comment marker with the name of the measure. A regular
  test compares it with `evals/report.md` and refuses a measure with a number but without a marker.
- **Rationale**: HTML comments are invisible in rendered Markdown, and the test makes FR-013 hold for
  the README of feature 007.
