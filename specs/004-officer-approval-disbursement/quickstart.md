# Quickstart: Officer Approval and Safe Disbursement

Formats are in [contracts/http-api.md](contracts/http-api.md).

## Setup

Follow the setup of `specs/001-loan-intake-policy/quickstart.md`, then add the demo officers to `.env`
(see `.env.example`):

```bash
OFFICER_KEYS={"officer-a":"<at least 16 characters>","officer-b":"<a different key>"}
```

Generate a key with `uv run python -c "import secrets; print(secrets.token_urlsafe(24))"`, then:

```bash
uv run alembic upgrade head
uv run fastapi dev app/main.py
```

`/docs` has an **Authorize** button for the two officer headers.

## Check the flow

Until feature 003 exists, nothing moves an application to `pending_approval` over HTTP, so the full flow
is checked by the tests:

```bash
uv run pytest tests/api/test_decisions.py tests/api/test_disbursement.py
uv run pytest tests/api/test_disbursement_concurrency.py
uv run pytest tests/api/test_status_history.py tests/unit/test_status.py
```

Over HTTP you can already check:

1. `GET /applications/{id}` without officer headers: `401 officer_not_recognized`.
2. The same request with officer A's headers: `200`, with one `status_history` entry.
3. `POST /applications/{id}/decision` on the new application: `409 invalid_transition`, and the message
   names `submitted`.

## What the tests cover

| Spec item | Covered by |
|---|---|
| SC-001: at least 100 disbursement requests, no duplicates | `test_disbursement_concurrency.py` |
| SC-002: no disbursement without an approval | constraint tests in `test_disbursement.py` |
| SC-003: every change outside the table is refused | every pair of statuses in `test_status.py`; every status and action in `test_decisions.py` and `test_disbursement.py` |
| SC-004: every change is in the history | `test_status_history.py` |
| SC-005: only a known officer with their own key | `test_officer_identity.py` |
| SC-006: an action answers within 2 seconds | timed in `test_status_history.py` |
| SC-007: the approver can never disburse | `test_disbursement.py` |
