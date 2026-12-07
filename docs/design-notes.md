# Design notes

One entry per real design decision: the decision, the options considered, and why.

## 2026-11-25: LLM provider is Groq, default model `openai/gpt-oss-120b`

**Decision.** The agent calls Groq's Chat Completions API through the official Groq Python SDK.
The default model is `openai/gpt-oss-120b`, set with `LLM_MODEL`. The constitution names no
provider; AGENTS.md section 6 holds the provider-specific rules.

**Options considered.**

| Option | For | Against |
|---|---|---|
| Claude API (`claude-opus-5-5`) | Strong tool use; the SDK has refusal and caching features | Paid per token from the first call; no free tier for a two-person portfolio project |
| OpenAI API, paid with ChatGPT Pro API credits | Credits come with an existing plan | Needs a Pro plan ($100+/month); ChatGPT Plus and the Codex sign-in give no API credits |
| Groq, `openai/gpt-oss-120b` | Free plan with no card; Developer plan at $0.15 / $0.60 per 1M tokens; tool use, strict structured outputs, `reasoning_effort`, automatic prompt caching | Free plan limits (8,000 tokens/min, 200,000 tokens/day per model); no parallel tool calls |
| Groq, `qwen/qwen3.8-27b` | Parallel tool calls | Preview model; $0.80 / $4 per 1M tokens; no `reasoning_effort` |
| Groq, `openai/gpt-oss-20b` | Cheaper and faster | Weaker reasoning, so less trustworthy evaluation numbers |

**Why.** Cost: development and tests use a scripted fake LLM, and the few live runs fit in Groq's
free plan. `openai/gpt-oss-120b` is a production model on Groq, so it is less likely to disappear
than a preview model. Sequential tool calls are enough for our loop and are simpler to explain.

**Consequences.**
- The live evaluation (feature 005) and the public demo (feature 007) must respect the rate
  limits. A full evaluation run may not fit in one day of the free plan; the Developer plan
  raises the limits.
- The constitution's principle VIII is now provider-neutral, so a later provider change
  only edits AGENTS.md section 6, not the constitution.

Prices and limits were read on 2026-11-25 from Groq's models, rate limits, and prompt caching
documentation.

## 2026-11-29: Round the annuity using its exact remainder

Use `Decimal` to compute the exact annuity numerator and denominator. Add one rupiah to the
whole quotient when there is a remainder. A fixed-precision division followed by a ceiling can
lose a tiny positive remainder and round down a whole rupiah.

## 2026-11-29: Give calculated values their own storage bounds

Migration `0002` widens the installment and ratio columns and records the policy rate without
rounding. Restricting inputs to the old output columns would reject valid submissions that need
to be stored and evaluated against policy, including submissions that fail it.

## 2026-11-29: Serialize evaluation writes by application

Lock the application row while allocating the next evaluation sequence. Relying on the unique
constraint alone would require retrying one of two evaluations that read the same previous
sequence. A row lock lets both append successfully and leaves evaluations for other applications
independent.

## 2026-11-29: Mask identifiers in application responses

Mask the NIK field and identifiers embedded in the name or purpose when building the retrieval
response. Masking only the dedicated field would expose the same NIK if it appeared in free text.
Masking before storage would alter the application used for later identity checks and review.

## 2026-12-03: Mask log output during FastAPI startup

Wrap the existing application and Uvicorn formatters before serving requests. Masking after
formatting covers interpolated arguments and tracebacks. Installing only a root handler would
miss Uvicorn's access records, which use their own handler.

## 2026-12-03: Compare the debt-service ratio before division

Compare existing installments plus the new installment with the policy limit multiplied by
monthly income. Comparing a rounded percentage can treat a ratio slightly above the limit as
equal to it. Multiplication keeps the rule exact and leaves rounding to the displayed percentage.

## 2026-12-03: Read and version the policy on each evaluation

Read the policy file for each evaluation and derive a version from the validated values. A
startup cache would require a restart to apply an edit. A manually maintained version number
could stay the same after a change. Saving the content hash with each evaluation preserves the
version that produced its results.

## 2026-12-03: Return validation codes without echoing values

Build HTTP 422 responses from field names, error codes, and validation messages. Returning
FastAPI's default error payload would include submitted values. The shared response keeps
enough detail to identify the field and lets the console translate the stable error codes.

## 2026-12-07: Put the latest evaluation outcome at the top of retrieval

The first timed review showed that readers could mistake the first historical evaluation for the
current outcome and overlook failed rules. Add a short summary of the latest outcome with the
rules and reasons that determined it. Reversing the history would address which evaluation
appears first, and readers would still need to scan all seven rules. The summary lets the history
follow its existing chronological contract.
