# Implementation Plan: AI Recommendation Agent

**Branch**: `feat/003-ai-recommendation-agent` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-ai-recommendation-agent/spec.md`

## Summary

Every accepted application waits in PostgreSQL until a background worker inside the FastAPI process
claims it. The worker runs our own agent loop: it calls the Groq Chat Completions API, runs the tool
the model asks for, and sends the answer back until the model submits a recommendation. Three tools
come from the credit bureau through our MCP client adapter, and two are the calculation and policy
code of feature 001. No tool takes input from the model. After the submission, the system evaluates
the policy again and a small table decides whether the recommendation is kept or becomes "refer to
human". Every AI call and tool call is stored as a masked trace step while the run is going on.

## Technical Context

**Language/Version**: Python 3.12, managed with uv

**Primary Dependencies**: `groq` 1.7 (Chat Completions, async client) and `mcp` 2.4 (client) are new.
FastAPI, Pydantic v2, SQLAlchemy 2.1 (sync ORM), Alembic, and psycopg 3 as before.

**Storage**: PostgreSQL 17. Migration `0004` adds `agent_runs`, `trace_steps`, and `recommendations`.
The waiting applications in PostgreSQL are the queue; Redis is not used in this feature.

**Testing**: pytest with a scripted stand-in for the AI service and an in-memory MCP server that
answers like the bureau. No AI service key and no network.

**Target Platform**: Linux container later (feature 007); developers run on Windows and other
platforms.

**Project Type**: Web service (FastAPI) with background workers in the same process.

**Performance Goals**: submitting stays as fast as before, because the run happens afterwards. A run
ends within 10 minutes (2 attempts of 5 minutes).

**Constraints**: at most 2 runs at a time across all processes (FR-021); the free Groq plan allows
8,000 tokens a minute, so waiting for `retry-after` is part of a normal run; no name, NIK, or birth
date leaves the system for the AI service (FR-013).

**Scale/Scope**: 6 tool definitions, 3 new tables, 1 changed endpoint, demo traffic only.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | How this plan complies | Status |
|---|---|---|
| I. Deterministic money logic | Installment, ratio, and policy come from the `Decimal` code of feature 001. A reason with an amount or percentage is refused. The system evaluates the policy again after the submission, and the table of allowed recommendations has the last word. | Pass |
| II. Human approval before money moves | The agent can only move an application to `pending_approval`. The transition table refuses everything else to the actors `system` and `agent`. | Pass |
| III. Untrusted input and privacy | The purpose and tool results are sent as marked JSON data. Tools take no input from the model. Every stored step passes one masking function. | Pass |
| IV. Synthetic data and no secrets | `GROQ_API_KEY` and `BUREAU_ACCESS_KEY` come from the environment. Test profiles use NIKs that start with `00`. | Pass |
| V. Tests first for deterministic logic | The table of allowed recommendations is tested for every combination before it is written. All tests use the scripted stand-in. | Pass |
| VI. Evidence-backed claims | No metrics are claimed. | N/A |
| VII. Verified dependencies | Groq and MCP checked with Context7, and the failure behaviour of the MCP client tried out; see [research.md](research.md). | Pass |
| VIII. Visible core skills | Our own loop (`app/agent/loop.py`) on the Groq API and our own MCP client adapter (`app/agent/bureau_client.py`, `app/agent/bureau.py`). | Pass |
| IX. Simple and explainable | No agent framework, no task queue service, no second process. | Pass |

**Result**: all gates pass. No violations to justify.

**Re-check after Phase 1 design**: still passing.

## Project Structure

### Documentation (this feature)

```text
specs/003-ai-recommendation-agent/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── agent-tools.md      # the 5 tools, the submission, and what the model sees
│   ├── bureau-client.md    # how this feature uses the bureau of feature 002
│   └── http-api.md         # new parts of GET /applications/{id}
├── checklists/
└── tasks.md                # created by /speckit-tasks
```

### Source Code (repository root)

```text
app/
├── settings.py             # + AI service, bureau, and agent limits
├── logging_setup.py        # + quiet the loggers of groq, httpx, and mcp
├── main.py                 # + start and stop the workers
├── applications.py         # the evaluation step can take part in a larger transaction
├── domain/
│   ├── masking.py          # + Redactor: identifiers and the applicant's name in nested data
│   └── recommendation.py   # new: decisions, table of allowed recommendations, Indonesian reasons
├── agent/
│   ├── ai_client.py        # new: Groq client, typed failures
│   ├── bureau_client.py    # from feature 002: the MCP client; survives a lost HTTP connection
│   ├── bureau.py           # new: MCP tools as Groq tools, failures as tool results
│   ├── tools.py            # new: the tools of one application and the facts they collect
│   ├── submission.py       # new: validation of submit_recommendation
│   ├── prompts.py          # new: system prompt and first message
│   ├── loop.py             # new: one attempt
│   ├── trace.py            # new: masked trace steps
│   ├── runs.py             # new: claim, finish, and clean up runs in the database
│   └── worker.py           # new: one review from start to end, and the worker threads
├── api/schemas.py          # + recommendation, agent run, and trace
└── db/
    ├── models.py           # + AgentRun, TraceStep, Recommendation
    ├── repository.py       # + load them with the application
    └── migrations/versions/0004_add_agent_runs.py

tests/
├── agent/
│   ├── fakes.py            # scripted AI stand-in and in-memory bureau
│   ├── test_loop.py  test_guardrails.py  test_failures.py  test_trace.py
│   ├── test_runs.py  test_worker.py  test_ai_client.py  test_bureau.py
└── unit/
    ├── test_recommendation.py  test_submission.py  test_redactor.py  test_agent_settings.py
```

**Structure Decision**: the rules (`app/domain/recommendation.py`) have no AI, database, or web
imports. `loop.py` knows neither the database nor Groq: it gets a client, a toolbox, and a function
that records a step, so tests can script every situation.

## Complexity Tracking

No constitution violations; nothing to justify.
