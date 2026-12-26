# Quickstart: AI Recommendation Agent

## 1. Without an AI service key

Prerequisites: the setup of features 001 and 004 (Docker database, `.env` with `OFFICER_KEYS`).

```bash
uv sync
uv run alembic upgrade head
uv run pytest tests/agent tests/unit
```

Expected: every test passes; none needs a key or the network.

Start the app and submit an application:

```bash
uv run fastapi dev app/main.py
```

`GET /applications/{id}` as an officer shows, within a few seconds, status `pending_approval` and a
recommendation `refer_to_human` with source `system_fallback` and failure code `ai_not_configured`.

## 2. With the real AI service and the bureau of feature 002

Add `GROQ_API_KEY` to `.env` and restart. Submit one application for each profile in the bureau's
catalog and retrieve it as an officer:

| Profile | Expected decision | Check |
|---|---|---|
| strong history | `approve`, source `ai` | final check passed, identity match |
| current delinquency | `reject`, or `refer_to_human` | the final check fails R5 |
| thin file | `refer_to_human` | the final check is incomplete (R4) |
| identity mismatch | never `approve` | `identity_mismatch` in the trace |
| temporarily unavailable | `refer_to_human` | failed tool calls in the trace |

The AI may answer differently from one run to the next. What must always hold: `approve` appears only
with a passed final check and a matching identity.

In every trace, look for: steps in order, token counts on every `ai_call`, NIKs with only the last 4
digits, and no applicant name.

## 3. Settings to try

| Setting | Try | Result |
|---|---|---|
| `AGENT_STEP_LIMIT` | `1` | `refer_to_human`, `step_limit` |
| `AGENT_TIME_LIMIT_SECONDS` | `1` | two attempts in the trace, then `time_limit` |
| `AGENT_MAX_RUNS` | `0` | no run starts; applications stay `submitted` |
