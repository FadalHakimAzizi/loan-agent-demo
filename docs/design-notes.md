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
