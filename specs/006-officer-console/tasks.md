# Tasks: Officer Console

**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/pages.md](contracts/pages.md)

**Tests**: required by the constitution (principle V). Write the tests of a task group first.

## Phase 1: Setup

- [ ] T001 Add `itsdangerous` to `pyproject.toml`, the setting `SESSION_SECRET` to `app/settings.py` and
  `.env.example`, and HTMX 2.0.11 to `app/web/static/`

## Phase 2: Foundational

- [ ] T002 Write `app/web/pages.py`: render a page with the security headers, the "not found" page (FR-014)
- [ ] T003 [P] Test and write `app/web/display.py`: labels, rupiah, WIB time, compared values and thresholds
  of R1 to R7, in `tests/web/test_display.py`
- [ ] T004 [P] Write the base template and `app/web/static/app.css` for 1366 x 768 and larger (FR-015, SC-005)

## Phase 3: User Story 5 - Sign in as a demo officer (P2, first because every console page needs it)

**Independent Test**: list without session, wrong key, right key, sign out.

- [ ] T005 [US5] Test and write `app/web/sessions.py`: signed cookie, key tag, form token, in
  `tests/web/test_sign_in.py`
- [ ] T006 [US5] Sign-in and sign-out pages in `app/web/console.py` (FR-012)

## Phase 4: User Story 1 - Review applications (P1)

**Independent Test**: applications in every status; filter by each; open one of each kind.

- [ ] T007 [US1] Test and write the list query in `app/db/repository.py` (newest first, filter, 20 per page)
- [ ] T008 [US1] List page (FR-001) with an empty state, in `tests/web/test_list.py`
- [ ] T009 [US1] Detail page: applicant, recommendation with source, original, replacement, and failure,
  injection flag, evaluations, history, decision, disbursement (FR-002), in `tests/web/test_detail.py`
- [ ] T010 [US1] Trace by attempt, with long outputs shortened and expandable, and reasoning collapsed (FR-003)
- [ ] T011 [US1] Refresh every 5 seconds until the review ends (FR-004)

## Phase 5: User Story 2 - Approve or reject (P1)

**Independent Test**: approve with a passed check, approve without and with a note when it did not pass,
reject, and decide from an old page.

- [ ] T012 [US2] Decision form with the warning, `app/web/messages.py`, and the action (FR-005, FR-008, FR-009,
  SC-002), in `tests/web/test_actions.py`

## Phase 6: User Story 3 - Disburse safely (P1)

**Independent Test**: approver sees why not; ten quick presses give one disbursement.

- [ ] T013 [US3] Disburse form with one key per page, and the action (FR-006, FR-007, SC-004), in
  `tests/web/test_actions.py`
- [ ] T014 [US3] `app/web/static/console.js`: message after a lost connection, a time-out, or a server error,
  without changing the page (FR-008)

## Phase 7: User Story 4 - Submit a demo application (P2)

**Independent Test**: one application by hand, one with a demo applicant, one with errors, and the status page.

- [ ] T015 [US4] Test and write `app/web/demo_applicants.py` (FR-011) against the bureau catalog
- [ ] T016 [US4] Form, field errors in Indonesian, and confirmation in `app/web/applicant.py` (FR-010, SC-006),
  in `tests/web/test_applicant.py`
- [ ] T017 [US4] Status page without internal details (FR-016, SC-008)

## Phase 8: Polish

- [ ] T018 Test every page for markup as text (FR-014, SC-007) and for full NIKs and phone numbers (FR-013,
  SC-003), in `tests/web/test_safety.py`
- [ ] T019 Check in a real browser at 1366 x 768: no sideways scrolling, keyboard only, polling, double click,
  lost connection (FR-004, FR-015, SC-002, SC-004, SC-005)
- [ ] T020 [P] Design decisions in `docs/design-notes.md`, `notes/006-penjelasan.md`
- [ ] T021 `ruff check`, `ruff format --check`, `pytest`, and quickstart.md
- [ ] T022 Three people who did not build it find a pending application and decide within 2 minutes (SC-001).
  Needs humans

## Dependencies

Phases 1 and 2, then US5, US1, US2, US3. US4 needs only phase 2.
