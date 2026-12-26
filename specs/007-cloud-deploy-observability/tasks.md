# Tasks: Cloud Deployment and Observability

**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/configuration.md](contracts/configuration.md)

**Tests**: required by the constitution (principle V). Write the tests of a task group first.

## Phase 1: Setup

- [ ] T001 Add `redis` and `google-auth` to `pyproject.toml`, Redis to `docker-compose.yml` and CI, and the new
  settings to `app/settings.py` and `.env.example`

## Phase 2: Foundational

- [ ] T002 Test and write the start conditions of the public demo, in `tests/unit/test_demo_settings.py`
- [ ] T003 Test and write `app/visitors.py`: address behind trusted proxies, /64, keyed hash, in
  `tests/unit/test_visitors.py`

## Phase 3: User Story 2 - Keep AI usage within a budget (P1)

**Independent Test**: low limits; one visitor to its limit, then the budget to its end; no run starts after it.

- [ ] T004 [US2] Test and write the visitor limit in `app/usage.py`, and use it in the form and the JSON API
  (FR-006, FR-009), in `tests/usage/test_visitor_limit.py`
- [ ] T005 [US2] Test and write the daily AI budget in `app/usage.py`, count every AI step, and check it before a run
  (FR-007, FR-008, SC-002), in `tests/usage/test_ai_budget.py`
- [ ] T006 [US2] Explain the used-up quota on the confirmation and status pages (FR-008)

## Phase 4: User Story 1 - Try the whole demo from a public link (P1)

**Independent Test**: from the form to the disbursement in one browser without typing a key.

- [ ] T007 [US1] One-click sign-in as both demo officers (FR-012), in `tests/demo/test_public_demo.py`
- [ ] T008 [US1] Notices on the pages and the text for yesterday's status link (FR-013)
- [ ] T009 [US1] Migration 0006, the example applications, and the daily reset (FR-014), in
  `tests/demo/test_reset.py`
- [ ] T010 [US1] `GET /health`, `Dockerfile`, `.dockerignore`, `compose.demo.yml`, `deploy/demo_env.py` (FR-001,
  FR-002, FR-003)

## Phase 5: User Story 3 - Trace an agent run end to end (P2)

**Independent Test**: one run in the Compose demo; its trace holds every step and the bureau's spans.

- [ ] T011 [US3] Test and write `mcp_bureau/telemetry.py`: exporter with masking (FR-011), in
  `tests/unit/test_telemetry.py`
- [ ] T012 [US3] Test and write the spans of the run, attempts, steps, and final check (FR-010, SC-003), in
  `tests/agent/test_spans.py`
- [ ] T013 [US3] Send the bureau's spans, and accept calls from other hosts, in
  `tests/integration/test_bureau_http.py`

## Phase 6: User Story 4 - Deploy a new version safely (P2)

**Independent Test**: a clean checkout builds; the image holds no secret; changed secrets work after a restart.

- [ ] T014 [US4] `deploy/deploy.sh` and `deploy/README.md` with Secret Manager and a budget alert (FR-004, FR-005,
  SC-006)
- [ ] T015 [US4] Build the image in CI and check that it holds only the allowed files (SC-004)

## Phase 7: User Story 5 - Understand the project from the README (P2)

**Independent Test**: the reader can explain the architecture; every number has a source.

- [ ] T016 [US5] `README.md`: diagram, design decisions, limitations, local run, evaluation (FR-015, SC-007)

## Phase 8: Polish

- [ ] T017 Run the Compose demo in a real browser: the full flow, both limits, restart, Jaeger, Redis away
- [ ] T018 [P] Design decisions in `docs/design-notes.md`, `notes/007-penjelasan.md`
- [ ] T019 `ruff check`, `ruff format --check`, `pytest`, and quickstart.md
- [ ] T020 Deploy to Cloud Run by the documented steps (US4 in the cloud, FR-001, SC-008), put the public link in the
  README, check a trace in Cloud Trace (SC-003), and measure the load times (SC-005). Needs humans and accounts
- [ ] T021 One person who has never seen the project completes the flow in under 5 minutes (SC-001). Needs humans
- [ ] T022 A short demo animation and the evaluation numbers in the README (FR-015, SC-007). Needs a Groq key

## Dependencies

Phases 1 and 2, then US2, US1. US3 needs only phase 1. US4 and US5 come last.
