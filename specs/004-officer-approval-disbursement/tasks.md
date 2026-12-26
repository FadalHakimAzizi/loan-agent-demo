---

description: "Task list for feature 004: officer approval and safe disbursement"
---

# Tasks: Officer Approval and Safe Disbursement

**Input**: Design documents from `specs/004-officer-approval-disbursement/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included. Constitution principle V requires tests written before or with every state change.
Write each test task first and see it fail before its implementation task.

**Organization**: Tasks are grouped by user story. Stories 1 and 2 are the core; stories 3 to 5 prove the
refusals, the history, and the officer identity in full.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: The user story the task belongs to (US1–US5)
- Constrained fields are cited as `data-model.md <table>.<column>`

---

## Phase 1: Setup

- [X] T001 Add `OFFICER_KEYS` with two placeholder officers to `.env.example`, with a comment on how to generate a key (research.md decision 7)

---

## Phase 2: Foundational (Blocking Prerequisites)

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T002 [P] Write unit tests for the transition table in `tests/unit/test_status.py`: every one of the 36 pairs of statuses is allowed exactly when data-model.md "Status transitions" lists it, and only for the listed actor (spec FR-014); the refusal message names the current status and the allowed actions (spec FR-010, SC-003)
- [X] T003 Implement the statuses, the transition table, `check_transition()`, and `InvalidTransition` in `app/domain/status.py` so that T002 passes (research.md decision 5)
- [X] T004 [P] Write unit tests for officer keys in `tests/unit/test_officer_settings.py`: a JSON object is read; a key shorter than 16 characters, two officers with the same key, and an officer identity that is empty or longer than 50 characters are refused; no error message contains a key
- [X] T005 Add `officer_keys` with its validation to `app/settings.py` so that T004 passes (research.md decision 7)
- [X] T006 Add `StatusChange`, `Decision`, and `Disbursement` and the changed columns to `app/db/models.py`, with the constraints of data-model.md `applications.status`, `evaluations.identity_result`, `status_changes.application_id`, `status_changes.sequence`, `status_changes.from_status`, `status_changes.to_status`, `status_changes.actor`, `status_changes.officer_id`, `status_changes.note`, `decisions.application_id`, `decisions.decision`, `decisions.officer_id`, `decisions.note`, `decisions.policy_exception`, `disbursements.application_id`, `disbursements.decision`, `disbursements.approved_by`, `disbursements.officer_id`, `disbursements.amount`, `disbursements.idempotency_key`, and `disbursements.reference`
- [X] T007 Create migration `app/db/migrations/versions/0003_add_officer_decisions.py`, including the first history entry for applications that already exist, and check upgrade, downgrade, and "no difference from the models" in `tests/api/test_migrations.py`
- [X] T008 Add locking without waiting, `populate_existing` on locked loads, and `insert_status_change()` to `app/db/repository.py` (research.md decisions 3 and 4)
- [X] T009 Add `change_status()` to `app/applications.py`, record the first history entry in `submit_application()`, and accept `identity_result` in `evaluate_application()` (contracts/status-changes.md)
- [X] T010 Add the new tables, demo officer keys, default officer headers, and an anonymous client to `tests/conftest.py`, so the tests of feature 001 keep passing once `GET` needs an officer

**Checkpoint**: statuses, tables, and fixtures are ready; the whole feature 001 suite still passes.

---

## Phase 3: User Story 1 - Approve or reject a pending application (Priority: P1) 🎯 MVP

**Goal**: an officer's decision is recorded and moves the application to `approved` or `rejected`.

**Independent Test**: create applications in `pending_approval`, approve some and reject others, and check
status, decision, and history.

- [X] T011 [US1] Write API tests in `tests/api/test_decisions.py`: approve with a note after a passed final check; reject without a note; approval without a note is refused when the final check failed, is incomplete, has an unconfirmed or mismatched identity, or does not exist, and succeeds with a note as a policy exception; a note of only spaces counts as none; a note of 501 characters is refused; two simultaneous decisions give one decision and one refusal (spec FR-001, FR-002, Edge Cases)
- [X] T012 [US1] Implement `current_officer` in `app/api/officers.py` with the two headers and `hmac.compare_digest`, and its 401 handler in `app/main.py` (contracts/http-api.md)
- [X] T013 [US1] Implement `decide_application()` in `app/officer_actions.py`
- [X] T014 [US1] Add the decision schemas to `app/api/schemas.py`, the route `POST /applications/{id}/decision` in `app/api/officer_actions.py`, and the refusal handlers in `app/main.py`, so that T011 passes

---

## Phase 4: User Story 2 - Disburse an approved loan exactly once (Priority: P1)

**Goal**: one approved loan gives at most one disbursement, whatever is retried.

**Independent Test**: send the same disbursement request several times, at once and one after another, and
confirm exactly one disbursement.

- [X] T015 [P] [US2] Write API tests in `tests/api/test_disbursement.py`: a new disbursement (201), a replay (200, same body), a different key, a key used for another application, the approving officer with a new and with the original key, a missing, empty, and 101-character key; and database tests that an unapproved, rejected, self-approved, or second disbursement cannot be inserted directly (spec FR-003 to FR-009, FR-016, SC-002, SC-007)
- [X] T016 [P] [US2] Write concurrency tests in `tests/api/test_disbursement_concurrency.py`: at least 100 requests from parallel threads with repeated and different keys give one disbursement per application; a request that arrives while the row is locked gets `request_in_progress` (spec SC-001, FR-008, Edge Cases)
- [X] T017 [US2] Implement `disburse_application()` in `app/officer_actions.py`
- [X] T018 [US2] Add the disbursement schemas and the route `POST /applications/{id}/disbursement`, so that T015 and T016 pass

---

## Phase 5: User Story 3 - Refuse actions that do not fit the current status (Priority: P2)

**Goal**: every wrong action is refused with a message that names the status and changes nothing.

- [X] T019 [US3] Write and pass API tests in `tests/api/test_decisions.py` and `tests/api/test_disbursement.py` for approve, reject, and disburse from every status that does not allow them; each checks the code, the message, and that status, decision, disbursement, and history are unchanged (spec FR-010, SC-003)

---

## Phase 6: User Story 4 - See the full status history (Priority: P2)

**Goal**: retrieving an application shows every status change, the decision, and the disbursement.

- [X] T020 [US4] Write API tests in `tests/api/test_status_history.py`: the full path to `disbursed` lists five entries in order with time and actor; a refused request adds nothing; an identifier in a note is masked in the response and absent from the logs, while the stored note is unchanged; each officer action answers within 2 seconds (spec FR-011, FR-012, FR-015, SC-004, SC-006)
- [X] T021 [US4] Add the history, the decision, and the disbursement to `ApplicationOut` in `app/api/schemas.py` and load them in `app/db/repository.py`, so that T020 passes

---

## Phase 7: User Story 5 - Act only as a known officer (Priority: P2)

**Goal**: nothing is changed or revealed without a known officer and their own key.

- [X] T022 [US5] Write API tests in `tests/api/test_officer_identity.py` for the retrieval, the decision, and the disbursement: no headers, unknown officer, missing key, another officer's key, and no configured officers all give the same 401 and change nothing, also for an unknown application and an invalid body; `POST /applications` still works without officer headers (spec FR-013, FR-014, SC-005)
- [X] T023 [US5] Require `current_officer` on `GET /applications/{id}` in `app/api/applications.py`, so that T022 passes

---

## Phase 8: Polish

- [X] T024 [P] Add design notes to `docs/design-notes.md`: payout rules in PostgreSQL constraints, the idempotency key on the disbursement, waiting and not waiting for the row lock, and one answer for every failed officer check
- [X] T025 [P] Write `notes/004-penjelasan.md` in Indonesian (gitignored; AGENTS.md section 8)
- [X] T026 Follow `quickstart.md` against a running server and fix anything that does not match
- [X] T027 Run `uv run ruff check`, `uv run ruff format --check`, and `uv run pytest`, and keep the output for the pull request

---

## Dependencies & Execution Order

- Phase 1, then Phase 2, then the stories in order: US1 creates the officer check and the approval that US2
  needs. US3 to US5 depend on US1 and US2.
- T002 before T003, T004 before T005, T006 before T007.
- Parallel: T002 with T004; T015 with T016; T024 with T025.

## Implementation Strategy

1. Setup and Foundational, with the feature 001 suite still green.
2. US1 and US2 (the MVP of this feature).
3. US3 to US5, then Polish and `/speckit-converge`.

## Notes

- Nothing here calls the AI service; no API key is needed.
- Feature 003 uses `change_status()` and the final check of `evaluate_application()`.
