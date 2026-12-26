# Loan Application Agent

A small, complete lending workflow for a **fictional** Indonesian lender, "Demo Lending". A person applies for a
loan, an AI agent collects facts through tools and recommends *approve*, *reject*, or *refer to a human*, and
people decide. Money moves only after one officer approves and a different officer pays out, exactly once.

Two junior engineers built it as a portfolio project. All data is synthetic. It is not financial advice and does
not claim regulatory compliance.

**Public demo:** not deployed yet. The whole demo [runs on a laptop](#try-it-on-your-laptop) with Docker.

## How it works

```mermaid
flowchart LR
    applicant([Applicant]) -->|form| app
    officer([Two officers]) -->|console| app

    subgraph service [Lending app: FastAPI]
        app[Pages and JSON API]
        rules[Policy rules R1-R7<br/>Decimal, no AI]
        worker[Agent worker<br/>our own loop]
    end

    app --> rules
    worker --> rules
    worker -->|chat completions with tools| groq[[Groq<br/>gpt-oss-120b]]
    worker -->|MCP over HTTP| bureau[Credit bureau<br/>our own MCP server]
    app --- pg[(PostgreSQL<br/>applications, decisions,<br/>AI trace, queue)]
    worker --- pg
    app --- redis[(Redis<br/>daily limits and<br/>AI budget)]
    worker --- redis
    worker -.->|OpenTelemetry| traces[Jaeger or<br/>Cloud Trace]
    bureau -.-> traces
```

1. The applicant sends the form. The app checks the policy rules that need no credit data and stores the result.
2. A worker takes the application from a queue in PostgreSQL. The AI calls tools: identity check, credit report, and
   active loans (served by the bureau over MCP), then the installment and the policy rules.
3. The AI must answer with the `submit_recommendation` tool, with reasons that name the facts they rest on.
4. **A final check in plain code** applies the policy to the bureau's own answers, not to what the AI wrote. A
   recommendation that the policy does not allow becomes "refer to a human". So does an AI failure, a timeout, or a
   used-up budget.
5. Officer A reads the recommendation, every rule, and every step of the AI, then approves or rejects. Officer B
   pays out. The database itself refuses a second payout.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> submitted
    submitted --> in_review: worker takes it
    in_review --> pending_approval: recommendation
    pending_approval --> approved: officer A
    pending_approval --> rejected: officer A or B
    approved --> disbursed: officer B, once
```

## Try it on your laptop

You need Docker and [uv](https://docs.astral.sh/uv/). A Groq key is optional: without one, every application is
referred to an officer and everything else works.

```bash
uv run python deploy/demo_env.py     # once: writes .env.demo with random local secrets
# optional: put your key from https://console.groq.com/keys after GROQ_API_KEY= in .env.demo
docker build -t loan-agent .
docker compose -f compose.demo.yml --env-file .env.demo up -d --wait
```

- **http://127.0.0.1:8080**: send a prepared applicant, then open the officer console and sign in with one click as
  Officer Demo A to approve and as Officer Demo B to pay out.
- **http://127.0.0.1:16686** (Jaeger): one trace per agent run, across the app and the credit bureau.
- **`config/policy.yaml`**: change a limit, for example `max_amount`, and send the same application again. No restart is
  needed. Earlier applications keep their result and the version of the policy that produced it.

Stop it with `docker compose -f compose.demo.yml --env-file .env.demo down`.

## What to look at

| Topic | Where | In short |
|---|---|---|
| Agent loop with tool calling | [app/agent/loop.py](app/agent/loop.py) | our own loop: limits, retries, one answer per tool call, no agent framework |
| Model Context Protocol | [mcp_bureau/](mcp_bureau), [app/agent/bureau_client.py](app/agent/bureau_client.py) | our own server and client, over stdio and HTTP |
| Structured output | [app/agent/submission.py](app/agent/submission.py) | the answer is a tool call, validated with Pydantic |
| Guardrails | [app/domain/recommendation.py](app/domain/recommendation.py) | the final check is code; masked identifiers; a flag for injected instructions |
| Money logic | [app/domain/rules.py](app/domain/rules.py), [money.py](app/domain/money.py) | `Decimal` and pure functions, tested first |
| Four eyes and exactly-once payout | [app/officer_actions.py](app/officer_actions.py) | row locks, idempotency keys, a unique constraint |
| Redis | [app/usage.py](app/usage.py) | visitor limit and AI budget per day, with atomic counters |
| Officer console | [app/web/](app/web) | server-rendered with Jinja2 and HTMX, no build step |
| Observability | [app/agent/spans.py](app/agent/spans.py), [mcp_bureau/telemetry.py](mcp_bureau/telemetry.py) | one trace across two services, without personal data |
| LLM evaluation | [evals/](evals) | 23 scenarios with fixed expected results |
| Deployment | [Dockerfile](Dockerfile), [deploy/](deploy) | one image, two services, steps for Cloud Run |

## Design decisions

The reasons and the options we did not take are in [docs/design-notes.md](docs/design-notes.md). The main ones:

- **The AI recommends and never decides.** It cannot change a rule, an amount, or a status. Code checks its answer.
- **The AI's tools take no input.** They always act on the application under review, so a manipulated model cannot ask
  for somebody else's credit report.
- **PostgreSQL is the queue** of agent runs. There is no message broker to run and explain.
- **Limits fail in different directions.** Without Redis the visitor limit steps aside, but no AI run starts, because
  only the budget caps the cost.
- **The demo resets itself** at the first start or check of a new day, so nothing has to run at midnight.

Every feature was specified before it was built, with [GitHub Spec Kit](https://github.com/github/spec-kit). The
specifications, plans, and tasks are in [specs/](specs), and the project rules are in the
[constitution](.specify/memory/constitution.md).

## Evaluation

The evaluation sends 23 scenarios through the real agent: clear approvals and rejections, borderline cases, thin
credit files, and injected instructions. It has not run against the real AI service yet, so this page makes no
statement about how well the agent does. When it has run, the results appear here, and a test compares every quoted
number with the report.

```bash
uv run python -m evals     # uses your own Groq key and quota; continues where it stopped
```

## Known limitations

- The applicants, the credit bureau, and the payout are fictional. A payout is a record in the database.
- The policy is a teaching example with seven rules, not a credit risk model.
- Not deployed yet. The steps in [deploy/](deploy) were checked with a stand-in for the Google Cloud tools only.
- Groq's free plan allowed 100 requests a day in December 2026. A complete review needs at least 6, so the AI reviews at
  most 16 applications a day.
- The public demo reviews one application at a time, and visitors behind one address share a limit.
- Officers have one key each, and signing out does not end a session cookie that somebody copied. A real lender needs
  single sign-on and sessions on the server.
- The flag for injected instructions can be wrong in both directions. It only informs the officer.

## Development

```bash
cp .env.example .env            # then set the password in its three places
docker compose up -d            # PostgreSQL and Redis for development and tests
uv sync --locked
uv run alembic upgrade head
uv run fastapi dev app/main.py  # http://127.0.0.1:8000, API documentation at /docs

uv run ruff check && uv run ruff format --check && uv run pytest
```

The tests use a scripted AI and need no key. Python 3.12, FastAPI, SQLAlchemy 2, PostgreSQL 17, Redis 8, and the Groq,
MCP, and OpenTelemetry SDKs.
