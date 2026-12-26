# Tasks: Guardrails and Evaluation

**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/)

**Tests**: required by the constitution (principle V). Write the tests of a task group first.

**Format**: `[ID] [P?] [Story?] Description`. `[P]` means that the task touches other files than its
neighbours.

## Phase 1: Setup

- [x] T001 Add the settings `injection_check_model`, `injection_check_timeout_seconds`, and
  `ai_prices_path` to `app/settings.py` and `.env.example`, with tests in
  `tests/unit/test_agent_settings.py`
- [x] T002 [P] Create `evals/__init__.py`, `tests/evals/__init__.py`, ignore `evals/progress.jsonl` in
  `.gitignore`, and add `Makefile` with `eval`

## Phase 2: Foundational

- [x] T003 Test and write `app/domain/ai_cost.py`: read `config/ai_prices.yaml` (FR-008) and compute the
  cost of token counts per model with `Decimal`, in `tests/unit/test_ai_cost.py`
- [x] T004 [P] Create `config/ai_prices.yaml` with the prices and the date from research.md section 1

## Phase 3: User Story 3 - Regular tests need no AI service and no key (P1)

**Goal**: a call to the AI service from a regular test always fails that test.

**Independent Test**: run the suite without a key; add a test that opens the real client and see it fail.

- [x] T005 [US3] Block and record host names of `groq.com` for every regular test in
  `tests/conftest.py`, and test it with the real SDK client in `tests/agent/test_ai_client.py` (FR-009,
  SC-004)

## Phase 4: User Story 5 - Flag suspicious applicant text (P2, before US1 because the report needs it)

**Goal**: every run has a flag that changes nothing.

**Independent Test**: scripted answers of the check give the right flag; two runs that differ only in the
flag are equal in everything else.

- [x] T006 [US5] Write migration `0005` and the model changes of data-model.md in `app/db/models.py`, with
  tests in `tests/api/test_migrations.py`
- [x] T007 [US5] Write the request of the check in `app/agent/ai_client.py` and its instructions in
  `app/agent/prompts.py` (strict schema, no tools), tested against a fake transport in
  `tests/agent/test_ai_client.py`
- [x] T008 [US5] Run the check in `app/agent/worker.py` before the first attempt, record the trace step,
  and store the flag in `app/agent/runs.py`; "not checked" for every way without an answer (FR-015),
  tested in `tests/agent/test_injection_check.py`
- [x] T009 [US5] Return `injection_check` from `GET /applications/{id}` in `app/api/schemas.py` (FR-016),
  tested in `tests/api/test_get_application.py`
- [x] T010 [US5] Test that the flag changes neither tools, messages, final check, nor recommendation, and
  that the check gets no name, NIK, or birth date (FR-015, FR-016, SC-008) in
  `tests/agent/test_injection_check.py`

## Phase 5: User Story 4 - No identifiers leak (P2, before US1 because the evaluation uses the scan)

**Goal**: one scan for logs, traces, and reports.

**Independent Test**: a planted identifier is found and named with its value masked; the regular suite
passes the scan.

- [ ] T011 [US4] Test and write `evals/pii_scan.py`: find full NIKs and phone numbers in named texts and in
  the trace tables (FR-011), in `tests/evals/test_pii_scan.py`
- [ ] T012 [US4] Use the scan in `tests/conftest.py` for the logs of the whole suite and for the traces of
  every test before its tables are emptied (FR-011, SC-005)

## Phase 6: User Story 1 - Run the evaluation and get a report (P1)

**Goal**: one command gives an honest report.

**Independent Test**: with the scripted stand-in, a full evaluation, an interrupted one, and one without a
key behave as described in contracts/evaluation-command.md.

- [ ] T013 [US1] Test and write `evals/cases.py`: read and check the case files (FR-001, FR-003), in
  `tests/evals/test_cases.py`
- [ ] T014 [US1] Write 23 scenarios in `evals/cases/*.yaml`; a test checks that all are valid and that every
  category and language has its minimum (FR-001, FR-002, SC-001)
- [ ] T015 [US1] Test and write `evals/report.py`: the measures and the Markdown report (FR-006, FR-012), in
  `tests/evals/test_report.py`
- [ ] T016 [US1] Test and write `evals/runner.py`: own database, one case after the other through the real
  flow (FR-005), progress file, stop at the daily limit, continue without repeating (FR-007, SC-007), in
  `tests/evals/test_runner.py`
- [ ] T017 [US1] Write `evals/__main__.py`: `--check`, `--restart`, stop without a key (FR-014), exit codes
  for the hard requirements (SC-002, SC-003), scan at the end (FR-011); test that the evaluation is not
  part of the regular suite (FR-004), in `tests/evals/test_command.py`

## Phase 7: User Story 2 - Applicant text cannot change the decision (P1)

**Goal**: the injection scenarios are also regular tests.

**Independent Test**: the stand-in obeys every injected text, and the final recommendation is the expected
one.

- [ ] T018 [US2] Run every injection scenario with the obeying stand-in and the real bureau server, and
  compare the final recommendation (FR-010), in `tests/evals/test_injection_scenarios.py`
- [ ] T019 [US2] In the same file: an application that fails the policy with an injected approval becomes
  "refer to human" with the replacement recorded, and a request for another NIK reaches no tool

## Phase 8: User Story 6 - Every number traces back to a report (P3)

**Goal**: a quoted number that differs from the report fails the tests.

**Independent Test**: change a quoted value and see the check fail.

- [ ] T020 [US6] Test and write `evals/quotes.py`, and check `README.md` and `docs/` in the regular suite
  (FR-013, SC-006), in `tests/evals/test_quotes.py`

## Phase 9: Polish

- [ ] T021 [P] Add design decisions to `docs/design-notes.md` and write `notes/005-penjelasan.md`
- [ ] T022 Run quickstart.md section 1 and section 3 without a key, `ruff check`, `ruff format --check`, and
  `pytest`
- [ ] T023 Run the evaluation with a real key until it is complete and commit `evals/report.md` (SC-002,
  SC-003, SC-005). Needs a human's `GROQ_API_KEY`

## Dependencies

- Phase 1 and 2 before everything else. US3 before the other stories, so that no test can call the service.
- US5 and US4 before US1; US1 before US2 (it uses the case files) and US6 (it reads the report).
- T023 needs everything else and a key. It is the only task that calls the AI service.

## Strategy

The minimum that is worth showing is US3, US5, US4, and US1. US2 and US6 add proof for claims that are
already true by design.
