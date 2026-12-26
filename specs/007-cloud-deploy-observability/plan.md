# Implementation Plan: Cloud Deployment and Observability

**Branch**: `feat/007-cloud-deploy-observability` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/007-cloud-deploy-observability/spec.md`

## Summary

One container image runs both services. Redis counts submissions per visitor and the day's AI usage, so a
public demo stays within its budget. A `PUBLIC_DEMO` setting adds one-click sign-in, the notices, and the
daily reset. OpenTelemetry records every agent run as one trace across both services. The whole demo runs on
a laptop with Docker Compose first; the same image and settings are prepared for Google Cloud Run. The real
cloud deployment is a later step that a team member starts.

## Technical Context

**Language/Version**: Python 3.12, managed with uv

**Primary Dependencies**: `redis` 8 (new), `google-auth` 2 (new, only for sending traces to Google Cloud),
OpenTelemetry SDK and OTLP exporter 1.45 (already installed with FastAPI)

**Storage**: PostgreSQL 17 for all application data, one new table `demo_resets`. Redis 8 with append-only
persistence for the daily counters.

**Testing**: pytest against a real Redis and PostgreSQL, spans read from memory; a run of the whole Compose
demo in a real browser.

**Target Platform**: Docker on a laptop; Google Cloud Run (Singapore) with Neon PostgreSQL, Upstash Redis,
Secret Manager, and Cloud Trace

**Project Type**: Web service and MCP server, one image

**Performance Goals**: first page within 10 seconds after idle and within 2 seconds otherwise (SC-005)

**Constraints**: US$5 a month (SC-006); 150,000 AI tokens and US$0.50 a day; no secret in the image

**Scale/Scope**: one public demo, a few visitors a day, one agent run at a time

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | How this plan complies | Status |
|---|---|---|
| I. Deterministic money logic | Budget cost uses `Decimal` and is counted in whole units, never `float`. The policy is not touched. | Pass |
| II. Human approval before money moves | One-click sign-in starts a normal officer session. The four-eyes rule still applies, also to the example applications, which are made with the real functions. | Pass |
| III. Untrusted input and privacy | Spans carry names, results, times, and tokens, never inputs or outputs; every text in them is masked again. Visitor addresses are stored only as a keyed hash for two days. | Pass |
| IV. Synthetic data and no secrets | Secrets come from the environment or Secret Manager. The image is built from a list of allowed folders. | Pass |
| V. Tests first for deterministic logic | Counters, settings, reset, examples, and spans have tests and need no API key. | Pass |
| VI. Evidence-backed claims | The README has no evaluation numbers until a real report exists. The link and the measured criteria stay open tasks. | Pass |
| VII. Verified dependencies | Redis, OpenTelemetry, Docker, uv, and Google Cloud checked in their documentation; see [research.md](research.md). | Pass |
| VIII. Visible core skills | The trace shows our loop, our MCP client, and our MCP server in one picture. | Pass |
| IX. Simple and explainable | No scheduler, no collector, no infrastructure-as-code tool. | Pass |

**Result**: all gates pass. No violations to justify.

**Re-check after Phase 1 design**: still passing.

## Project Structure

### Documentation (this feature)

```text
specs/007-cloud-deploy-observability/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md
├── contracts/configuration.md   # settings, addresses, counters, spans
└── checklists/
```

### Source Code (repository root)

```text
app/
├── settings.py             # + public demo, Redis, limits, tracing
├── usage.py                # new: visitor limit and daily AI budget in Redis
├── visitors.py             # new: who a visitor is, behind trusted proxies
├── demo_reset.py           # new: the daily reset
├── demo_examples.py        # new: the five example applications
├── main.py                 # + /health, tracing, 429
├── agent/                  # + spans, usage counting, reset before claiming
├── db/                     # + demo_resets, migration 0006
└── web/                    # + notices, one-click sign-in, quota messages
mcp_bureau/telemetry.py     # new: sends spans, used by both services
Dockerfile  .dockerignore  compose.demo.yml
deploy/                     # demo_env.py, deploy.sh, README.md
README.md                   # new
tests/                      # usage/, demo/, telemetry tests
```

**Structure Decision**: the new modules sit next to `app/applications.py`, because they are used by the API,
the pages, and the worker. `telemetry.py` lives in `mcp_bureau`, because the lending app already depends on
that package and the bureau must not depend on the lending app.

## Complexity Tracking

No constitution violations; nothing to justify.
