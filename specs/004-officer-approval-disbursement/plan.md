# Implementation Plan: Officer Approval and Safe Disbursement

**Branch**: `feat/004-officer-approval-disbursement` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-officer-approval-disbursement/spec.md`

## Summary

Officers approve or reject an application in `pending_approval` with
`POST /applications/{id}/decision`, and a second officer pays out an approved one with
`POST /applications/{id}/disbursement`, which needs an `Idempotency-Key` header. Every officer
request carries the officer's identity and own key. A small transition table in `app/domain` decides
which status changes exist, and every change adds one row to an append-only history. PostgreSQL
constraints, not only Python, guarantee that a disbursement belongs to an approved application, comes
from a different officer, and exists at most once. `GET /applications/{id}` now needs an officer and
also returns the history, the decision, and the disbursement.

## Technical Context

**Language/Version**: Python 3.12, managed with uv

**Primary Dependencies**: FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.1 (sync ORM),
Alembic, psycopg 3. No new dependency.

**Storage**: PostgreSQL 17. Migration `0003` adds `status_changes`, `decisions`, and
`disbursements`, one column on `evaluations`, and a status check on `applications`.

**Testing**: pytest. The transition table and officer keys are tested without a database. The
endpoints, constraints, and concurrency are tested against PostgreSQL. No AI service key is needed.

**Target Platform**: Linux container later (feature 007); developers run on Windows and other
platforms.

**Project Type**: Web service (FastAPI) with a domain package.

**Performance Goals**: an officer action answers within 2 seconds (SC-006). Demo traffic only.

**Constraints**: at most one disbursement per application under concurrent requests (FR-008); no
disbursement without an approval on any path into the database (FR-003); officer keys never in the
repository, logs, or responses.

**Scale/Scope**: 2 new endpoints, 1 changed endpoint, 3 new tables, 6 statuses, 2 or more officers.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | How this plan complies | Status |
|---|---|---|
| I. Deterministic money logic | The amount is copied from the stored `Decimal`; nothing is calculated. No AI in this feature. | Pass |
| II. Human approval before money moves | A composite foreign key and check constraints make an unapproved, self-approved, or second disbursement impossible to store. The API applies the same rules first and explains each refusal. | Pass |
| III. Untrusted input and privacy | Notes are data. They are stored as written, never logged, and masked when displayed. | Pass |
| IV. Synthetic data and no secrets | Officer keys come from the environment variable `OFFICER_KEYS`. `.env.example` holds placeholders only. | Pass |
| V. Tests first for deterministic logic | Every pair of statuses is tested against the transition table before the code is written. | Pass |
| VI. Evidence-backed claims | No metrics are claimed. | N/A |
| VII. Verified dependencies | Checked with Context7; IDs are in [research.md](research.md). | Pass |
| VIII. Visible core skills | Not touched. | N/A |
| IX. Simple and explainable | No state-machine library, no login framework, no separate idempotency table, no triggers. | Pass |

**Result**: all gates pass. No violations to justify.

**Re-check after Phase 1 design**: still passing.

## Project Structure

### Documentation (this feature)

```text
specs/004-officer-approval-disbursement/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── http-api.md         # decision, disbursement, and the changed GET
│   └── status-changes.md   # Python interface that feature 003 uses
├── checklists/requirements.md
└── tasks.md                # created by /speckit-tasks
```

### Source Code (repository root)

```text
app/
├── settings.py             # + officer_keys
├── main.py                 # + officer routes and handlers for refusals
├── applications.py         # + change_status(); submit records the first history entry;
│                           #   evaluate_application() can mark the final check
├── officer_actions.py      # new: decide_application(), disburse_application()
├── api/
│   ├── applications.py     # GET needs an officer
│   ├── dependencies.py     # new: the application identifier, same 404 for unknown and malformed
│   ├── officers.py         # new: current_officer dependency
│   ├── officer_actions.py  # new: the two POST routes
│   └── schemas.py          # + decision, disbursement, and history models
├── domain/
│   └── status.py           # new: statuses, transition table, refusal message
└── db/
    ├── models.py           # + StatusChange, Decision, Disbursement
    ├── repository.py       # + lock without waiting, insert_status_change()
    └── migrations/versions/0003_add_officer_decisions.py

tests/
├── conftest.py             # + officer keys and default officer headers
├── unit/test_status.py
├── unit/test_officer_settings.py
└── api/
    ├── test_officer_identity.py
    ├── test_decisions.py
    ├── test_disbursement.py
    ├── test_disbursement_concurrency.py
    └── test_status_history.py
```

**Structure Decision**: same layers as feature 001. `app/domain/status.py` has no database or web
imports. `app/officer_actions.py` is the use-case layer that the routes call now and the console
(feature 006) calls later.

## Complexity Tracking

No constitution violations; nothing to justify.
