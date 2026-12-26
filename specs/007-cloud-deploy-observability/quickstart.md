# Quickstart: Cloud Deployment and Observability

Needs Docker. A Groq key is optional: without it every application is referred to an officer.

```bash
uv run python deploy/demo_env.py          # once: writes .env.demo with random local secrets
docker build -t loan-agent .              # again after every change of the code
docker compose -f compose.demo.yml --env-file .env.demo up -d --wait
```

To use the AI, put `GROQ_API_KEY=...` in `.env.demo` before the last command.

1. Open `http://127.0.0.1:8080`. The form shows the demo notice and the three steps.
2. Send a demo applicant. Follow its status page.
3. Open `/konsol`, choose "Masuk sebagai Officer Demo A", and approve the application.
4. Sign out, choose "Masuk sebagai Officer Demo B", and disburse it.
5. Open `http://127.0.0.1:16686` (Jaeger), service `loan-agent`. The trace of the run holds the spans of both
   services.
6. Set `VISITOR_DAILY_LIMIT=1` in `.env.demo`, run the last command again, and send two applications. The second is
   refused with a polite message.
7. Set `AI_DAILY_TOKEN_BUDGET=0` in the same way. A new application goes straight to an officer, and the status page
   says why.
8. Restart with `docker compose … restart`. Applications and counters are still there.

Stop it with `docker compose -f compose.demo.yml --env-file .env.demo down`. Add `-v` to delete its data too.

Automatic checks: `docker compose up -d` (PostgreSQL and Redis for tests), then `uv run pytest`.

Cloud steps: [deploy/README.md](../../deploy/README.md).
