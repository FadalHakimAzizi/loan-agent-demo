# Research: Cloud Deployment and Observability

Checked on 2026-12-26 with Context7 (`/redis/redis-py`, `/open-telemetry/opentelemetry-python` 1.45.2,
`/astral-sh/uv`, `/websites/docker_compose`, `/googleapis/google-auth-library-python`,
`/sqlalchemy/sqlalchemy`) and the official pages of Google Cloud, Neon, Upstash, Jaeger, and Groq.

## 1. Counters in Redis

- **Decision**: Redis holds two kinds of counters, each with the WIB date in its key and an expiry of two
  days: submissions per visitor, and the tokens and cost of the day.
- **Rationale**: counting is one atomic command, old counters disappear by themselves, and the counters are
  not part of the data that the daily reset removes. PostgreSQL could do the same with a table and a clean-up;
  Redis is the usual tool for this, and the team wants to show it.
- **Persistence**: append-only file, so a restart does not give everybody a new quota (FR-009).
- **When Redis is away**: submissions are still accepted, and no agent run starts, so applications wait. The
  visitor limit is only a protection, but the budget is the real cap and must fail closed.
- Usage that could not be sent is kept in memory and sent before the next budget check.

## 2. What counts as used

- **Decision**: every stored AI step counts, the injection check too: input plus output tokens, and the cost at
  the list prices of `config/ai_prices.yaml`. The cost is counted in whole picodollars (10^-12 US$), because
  Redis counts integers exactly and a price per million tokens has at most 6 decimals.
- A run starts only if both budgets have something left. The public demo allows one run at a time, so the
  budget is exceeded by at most one run (SC-002).
- **Groq's free plan today**: 10 requests a minute, **100 requests a day**, 8,000 tokens a minute, 200,000
  tokens a day for `openai/gpt-oss-120b`. The spec assumed that the provider's limit is rarely reached first.
  With 100 requests a day that may no longer hold. The run then follows feature 003 (retry once, then refer).

## 3. Who is a visitor

- **Decision**: the network address, as an HMAC with the session secret. IPv6 addresses count by /64, because
  one home has a whole /64.
- Behind a proxy the address comes from `X-Forwarded-For`. Everything left of the entries that trusted proxies
  added can be forged, so the app counts from the right: `TRUSTED_PROXIES=1` on Cloud Run (Cloud Run appends
  the address it saw), 0 on a laptop.
- Visitors in one office share an address and a quota. The limit is a setting.

## 4. Daily reset without a scheduler

- **Decision**: the worker checks once per poll whether today's reset was done, and the app does it at start.
  The table `demo_resets` holds the days. It runs in one transaction under the lock that claiming a run uses.
- **Rationale**: with no instance running at midnight, a scheduler would have to wake the service. The first
  start of the day does the reset before the first page is served, so nobody sees yesterday's data.
- The reset removes applications of earlier days only. A visitor who submits right after midnight keeps the
  application. It waits while a run is in progress.
- It runs only with `PUBLIC_DEMO=true`. The Compose demo has its own database, so it can never touch the
  development database.

## 5. Example applications

- **Decision**: five, made with the functions that the app itself uses: one waiting for the AI, one pending,
  one approved by officer A (ready for B to disburse), one rejected, one disbursed.
- The four prepared ones have no AI review. Their recommendation is the system's referral with the reason that
  the example was prepared without AI, so the demo never shows an invented AI answer.
- Only one uses the AI, because each run takes 7 to 9 of the 100 daily requests and visitors wait behind it.

## 6. Tracing

- **Decision**: OpenTelemetry with OTLP over HTTP. Jaeger 2 shows the traces on a laptop, Cloud Trace in the
  cloud. Only `OTEL_EXPORTER_OTLP_ENDPOINT` differs. Without it nothing is sent.
- MCP SDK 2.4.1 already makes spans for every call and passes the trace context to the server, so the bureau
  joins the trace once it has an exporter.
- Span names and token attributes follow the OpenTelemetry conventions for generative AI.
- An exporter of our own masks every text and drops recorded exceptions, because the SDK's client records
  exceptions whose text we do not control.
- **Found while implementing**: FastAPI 0.165 makes spans of its own for every request once tracing is on, with
  the address of the page. An application's reference is all that protects its status page, so this is switched
  off and only agent runs are traced.
- Cloud Trace accepts OTLP at `telemetry.googleapis.com` with Google credentials. 2.5 million spans a month
  are free; a run makes about 30.
- **Alternative considered**: Langfuse or another LLM tracing product. It would show prompts nicely, but the
  console already does, and the spec asks for one trace across services.

## 7. One image, two services

- **Decision**: `python:3.12-slim`, dependencies installed by uv from the lock file in a build stage, a user
  without root rights. The app's start command first runs the migrations.
- `.dockerignore` refuses everything and allows five entries, so a new secret file can never slip in.
- **Found while planning**: the bureau's HTTP server accepted only the host names `localhost` and `127.0.0.1`
  (a default of the MCP SDK against DNS rebinding), so every call from another container would fail. The access
  key already protects it, so the host check is switched off.

## 8. Cloud platform

- **Cloud Run**, Singapore. The app uses instance-based billing, because agent runs happen outside requests,
  and at most 1 instance. It scales to zero: an instance stays up to 15 minutes after the last request, which
  is longer than a run may take (10 minutes). Cloud Run does not promise those minutes. A run that is cut off is
  ended at the next start and referred to an officer (feature 003).
- The bureau uses instance-based billing too, because its traces are sent in the background, after the answer.
- **Cost**: Singapore has tier 2 prices, US$0.0000216 per vCPU-second and US$0.0000024 per GiB-second. One vCPU with
  512 MiB costs about US$0.08 an hour. The free allowance covers about 55 hours a month, and US$5 pays for
  about 60 more, so the two services together may be awake almost 4 hours a day. A bot that keeps it awake all month would cost
  more, so the steps include a budget alert.
- **Neon** (free: 1 GB, 100 compute hours a month) and **Upstash Redis** (free: 250 MB, 500,000 commands a month) are
  the managed stores. Both close idle connections, so the pool tests a connection before it uses it.
- **Secret Manager**: 6 active secret versions are free, and the demo has exactly 6 secrets.
- `/health` is the start-up probe. Cloud Run reserves some paths that end in `z`, so it is not `/healthz`.
- The bureau is open to the internet but refuses every call without its key (FR-002). Google's own access check
  is not used, because it needs the same `Authorization` header.
- **Not tested yet**: `gcloud` is not installed and nothing is deployed. `deploy/deploy.sh` ran against a stand-in for
  `gcloud` that starts local containers with the same settings and memory limit.
