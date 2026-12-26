# One image for both services: the lending app (default command) and the credit bureau
# (python -m mcp_bureau --transport http). It holds no secrets; they come from the environment.
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=0 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim
RUN useradd --no-create-home --uid 10001 service
WORKDIR /srv
COPY --from=builder /srv/.venv .venv
COPY . .
ENV PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER service
EXPOSE 8080
# The database first, then the app. exec: the app receives the stop signal itself.
# No access log: it would hold visitors' addresses and links to their applications.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --no-access-log"]
