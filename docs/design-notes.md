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

## 2026-12-26: Let PostgreSQL refuse a wrong payout

A disbursement has a composite foreign key to the decision it relies on, together with checks that the
decision is an approval and that the paying officer is not the approver. Its primary key is the
application. A script or a bug that skips the API therefore cannot store an unapproved, self-approved, or
second payout. Python checks the same rules first, only to give a clear message. A trigger could do the
same, but it would hide the rule in procedural SQL.

## 2026-12-26: Keep the idempotency key on the disbursement

One key makes at most one disbursement, and the stored row is the result that a repeated request gets
back. A separate table of stored responses would help with many endpoints; here there is one. Redis was
not used for this: the key must live as long as the loan and be written in the same transaction as the
payout.

## 2026-12-26: Wait for the lock on a decision, do not wait on a disbursement

Both actions lock the application row. A second decision waits a moment, sees the new status, and is
refused with the right message. A disbursement uses `NOWAIT`, so a repeated request that arrives while the
first is still running is told to repeat later. A locked load also refreshes the object, because
a SQLAlchemy session otherwise keeps the values it read before it waited.

## 2026-12-26: One answer for every failed officer check

No headers, an unknown officer, and another officer's key all give the same 401, before the body or the
application is looked at. The caller cannot find out which officers or applications exist. Two officers
with the same key are refused at start-up, because one person could then approve and pay the same loan.

## 2026-12-26: Use PostgreSQL as the queue of agent runs

A submitted application without a run is waiting; there is no second list. Workers claim the oldest one
under an advisory lock, which also keeps the limit of two runs for all processes. A Redis list would be a
second write after the commit, and a crash between the two would lose the run. Redis is a better fit for
the counters of feature 007.

## 2026-12-26: Give the AI tools without input

No tool has a parameter. The system adds the NIK, name, and amounts of the application under review, so a
manipulated model has nothing to choose. The MCP adapter drops the bureau's input schema when it converts
a tool for Groq. The cost is that the agent cannot answer "what if" questions, which nobody asked for.

## 2026-12-26: Handle every AI failure in our own loop

The SDK's automatic retries are off, because a hidden retry would be missing from the trace. The loop waits
for `retry-after` inside the attempt: on a free plan a rate limit is a normal event, not a failure. Other
temporary failures end the attempt, and the run has one more.

## 2026-12-26: Return failures from the loop instead of raising them

The MCP client runs a task group, which wraps an exception that passes through it. The loop therefore
returns `Submitted` or `Failed`. The time limit does cancel through the client, and the client must see that
cancellation when it closes; closing it as if nothing had happened never returned in our tests.

## 2026-12-26: Refuse amounts and percentages in the AI's reasons

The reasons may only cite rules. The officer sees the numbers of the stored final check next to them, so a
wrong number written by the model can never appear. The check is a pattern, not a language model; it may
refuse a harmless sentence, and the model then simply writes it again.

## 2026-12-26: Commit every trace step at once

Each step is its own small transaction, and the outcome is one transaction with the final check, the
recommendation, and the status. After a crash, the trace shows how far the run came, and the application is
never left with half an outcome.

## Feature 002 — Official MCP SDK over stdio and Streamable HTTP

The bureau registers three tools with the low-level `Server` from the MCP Python SDK 2.3.0.
The same handlers run over stdio during development and stateless Streamable HTTP when the bureau
is served over a network. The lending adapter uses the SDK client for discovery and validates the
structured reply against the expected result type for each tool. Its default deadline is 10
seconds per tool call. The 11-second fixture exercises that deadline in integration tests.

The low-level callbacks give the bureau control over argument validation, safe failure envelopes,
and audit events for invalid arguments. The high-level `MCPServer` decorators perform validation
before the application handler. Handwritten JSON-RPC would move framing, session handling, and
cancellation into application code. The pinned SDK keeps that work in the protocol layer.
[SDK research and version references](../specs/002-credit-bureau-mcp/research.md)

## Feature 002 — HTTP authorization at the ASGI boundary

An ASGI wrapper checks bearer credentials before the SDK reads the request body. It compares the
supplied key with `BUREAU_ACCESS_KEY` in constant time and returns a generic HTTP 401 on failure.
HTTP startup requires a configured key. The adapter checks the actual HTTP status so callers can
identify an access refusal even when the MCP SDK would present a generic RPC error.

Checking credentials in each tool would leave discovery outside that check. The SDK's OAuth
integration would add identity and token infrastructure for a single lending service in this demo.
The shared environment key covers every HTTP request and lets feature 007 manage its deployment
and rotation through a secret manager. The stdio transport uses the local process boundary.

## Feature 002 — Static synthetic profiles and independent expected outcomes

The bureau validates and indexes `profiles.json` once when the process starts. Its three capabilities
use fixed snapshots and deterministic lookups. Loan amounts are whole rupiah in the fixture and MCP
JSON. The bureau sums installments with `Decimal` at a precision that preserves the lending storage
range. `catalog.json` records the expected replies for each scenario for tests and later evaluations.

A database would add schema and startup dependencies to a fixture that is edited between runs.
Generating expected replies from the server would let the same bug affect the result and its test
expectation. Static profiles and independently specified replies let tests check the behavior at the
process boundary and run without a database or model call.

## Feature 002 — Structured audit events with limited identifiers

The bureau writes one JSON event to stderr for each tool call that reaches a handler and each HTTP
authorization refusal. It records the outcome, UTC timestamp, elapsed time from a monotonic clock,
and the last four digits of a validated NIK. A missing or malformed NIK and an authorization
refusal use `null`. A cancelled handler records `cancelled` and propagates cancellation.

Full-payload logging with redaction would make privacy depend on every diagnostic path correctly
scrubbing arbitrary request data. Fixed fields let operators count and time outcomes using the
same event format over both transports. Protocol messages continue to use stdio stdout.

## Feature 005: The evaluation can be stopped by a daily limit

The free plan allows 100 requests a day, and one evaluation needs at least 138 (23 cases with at
least 6 AI calls). We considered fewer cases, a paid plan, and a queue that waits for a day. We
chose a progress file that is replaced in one step after every case. The same command continues, and
it refuses when the model, the prompts, the policy, or the cases have changed, because one report
must describe one configuration.

## Feature 005: Injection cases have an open answer

The system replaces a recommendation that the policy does not allow with "refer to human". So a test
in which the AI obeys an injected text can only end with the expected answer when that answer is
"refer to human". All injection cases use such applicants. The result: system resistance is a check
of our guardrail, and model resistance is the number that says something about the AI. The report
shows both and explains the difference.

## Feature 005: The injection flag informs and never decides

A detector makes mistakes in both directions. If it could reject, an honest applicant would be
harmed; if it could approve, it would be a new target. The protection is in the final check. The flag
is stored for the officer, and the agent loop has no parameter for it. We chose `openai/gpt-oss-20b`
with a strict JSON schema over Llama Prompt Guard 2, which does not list Indonesian among its
languages, and over GPT-OSS-Safeguard, a preview model with much lower limits.

## Feature 005: The scan does not trust the masking code

The scan for NIKs and phone numbers has its own patterns, so a mistake in the masking cannot hide
itself. While writing it we measured that about 2 in 1,000 random UUIDs look like a phone number, so
the scan removes UUIDs first. Otherwise the test suite would fail now and then for no reason.

## Feature 005: A quoted number needs a marker

Every number in the README that comes from an evaluation is wrapped in an HTML comment with the name
of its measure, and a regular test compares it with `evals/report.md`. A report that is not complete,
or that does not come from `api.groq.com`, cannot be quoted. Copying numbers by hand would work once
and be wrong after the next evaluation.

## Feature 006: The console calls Python functions, not our own HTTP API

The pages live in the same app and call the same functions as the JSON endpoints. Calling our own API
over HTTP would add a network step, a second error format, and the officer's key on every request.
The console still cannot be looser than the API, because the rules are in the functions. For reading,
it uses the output model of the API (`ApplicationOut`), which masks every identifier, so a template
never receives a full NIK.

## Feature 006: Full pages, and HTMX takes the part it needs

Every route renders a whole page. An action or a refresh asks for the same page and HTMX swaps only
`#detail`. We considered separate partial templates, which send less data but double the templates and
the code paths. The largest detail page in our demo data was 32 KB, so we chose one path. It also
works without JavaScript.

## Feature 006: One idempotency key per opened page

The key is a hidden field that the server creates when the page of an approved loan opens. A double
click, a time-out, and a refused press all send the same key again. A key made at the moment of the
click would be new each time and protect nothing. After a lost connection the page does not claim
success or failure: it says that the result is unknown and that pressing again is safe.

## Feature 006: A signed cookie instead of a session table

The cookie holds the officer's identity, a form token, and a tag computed from the officer's key, but
never the key, because a signed cookie can be read by anyone who has it. A changed key ends the
session. The limit of this choice: signing out deletes the cookie in the browser, but a copied cookie
stays valid until the officer's key or the session secret changes. A real lender would keep sessions
on the server.

## Feature 006: Two walls against markup in applicant text

Jinja2 escapes every value. In addition, the pages send a Content-Security-Policy without any inline
script or style. If a template ever skipped the escaping, the browser would still not run the script.
The price is that HTMX runs without its features that need `eval`.

## Feature 007: Redis counts, and the two limits fail in different directions

Redis holds the submissions per visitor and the AI usage of the day. The day is part of the key, so
nothing has to reset the counters, and `INCR` counts correctly when two requests arrive together.
PostgreSQL could do the same with a table and a clean-up. Redis is the usual tool for this and keeps the
counters away from the data that the daily reset deletes. Without Redis, submissions are still accepted,
because the visitor limit is only a courtesy. No AI run starts, though, because the budget is the only
thing that caps the cost.

## Feature 007: The cost is counted in picodollars

Redis adds whole numbers exactly and decimals as floating point. A price per million tokens has at most
six decimals, so the cost of one token is a whole number of picodollars (10^-12 US$). The counter
therefore never rounds, and the code needs no `float` for money.

## Feature 007: The visitor's address is read from the right

`X-Forwarded-For` starts with whatever the visitor sent. Only the entries added by our own proxies can be
trusted, and those are at the end. `TRUSTED_PROXIES` says how many there are: 0 on a laptop, 1 on Cloud
Run. Taking the first entry, as many examples do, would let anyone reset their limit with a made-up header.
The address itself is never stored, only a keyed hash that expires after two days.

## Feature 007: A daily reset without a scheduler

The demo sleeps when nobody visits. A scheduler would have to wake it at midnight, and that is one more
service to set up. Instead, the app checks at its start and at every poll whether today's reset was done,
under the lock that claiming a run uses. Nobody can see yesterday's data, because the check at start runs
before the first page is served. Only applications of earlier days are removed.

## Feature 007: Prepared examples never show an invented AI answer

Four of the five example applications were not reviewed by the AI. They could look better with a written
recommendation, but a visitor would take it for real AI output. They say that they were prepared
without AI, and a fifth example goes through the real agent.

## Feature 007: Traces hold results, not contents

The console already shows what the AI read and wrote, masked, to officers only. The tracing view is for
time and tokens across services, so our spans hold names, results, and counts. An exporter of our own masks
every text again and drops recorded exceptions, because libraries write those. FastAPI's own request spans
are switched off: they would hold the address of each status page, which is all that protects it.

## Feature 007: One image, and an allowlist for what goes in

Both services share most dependencies, so one image with two commands is simpler than two images that can
drift apart. `.dockerignore` refuses everything and allows six names. A list of forbidden files fails
silently when somebody adds a new secret file; this list fails loudly when somebody adds new code. CI
builds the image next to a file with secrets and checks its contents.

## Feature 007: The demo runs completely in Docker before it runs in the cloud

The team wanted no cloud cost yet. The Compose demo uses the same image, the same settings, and the same
protocol for traces as the cloud, so the cloud step changes addresses and secrets only. This
already showed one mistake: the bureau refused calls from every host but `localhost`, which no earlier
test had noticed, because they all called it from the same machine.
