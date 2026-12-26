---

description: "Task list for feature 003: AI recommendation agent"
---

# Tasks: AI Recommendation Agent

**Input**: Design documents from `specs/003-ai-recommendation-agent/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included. Constitution principle V requires tests written before or with every rule and status
change. No test needs an AI service key or the network.

**Organization**: Tasks are grouped by user story. The loop, tools, and storage are shared, so they are in
the foundational phase; each story then proves its own behaviour.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: The user story the task belongs to (US1–US4)

---

## Phase 1: Setup

- [X] T001 Add `groq` and `mcp` to `pyproject.toml` and `uv.lock`
- [X] T002 [P] Write tests for the new settings in `tests/unit/test_agent_settings.py`, then add the AI service, bureau, and agent settings to `app/settings.py` and `.env.example`: step limit 15, time limit 300 seconds, 2 runs at a time, bureau timeout 10 seconds, all changeable without code (FR-009, FR-015, FR-021)

---

## Phase 2: Foundational (Blocking Prerequisites)

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T003 [P] Write tests in `tests/unit/test_redactor.py` for masking nested data: NIKs, phone numbers, and the applicant's full name in any letter case and spacing, in keys, lists, and JSON text; numbers and other words stay as they are (FR-012)
- [X] T004 Add `Redactor` to `app/domain/masking.py` so that T003 passes
- [X] T005 [P] Write tests in `tests/unit/test_recommendation.py` for every combination of decision, identity result, and policy outcome against the spec's table "Allowed recommendations", and for the Indonesian replacement reason naming the rules or the identity result (FR-006, SC-001)
- [X] T006 Implement the decisions, the table, `replacement_reason()`, and the Indonesian failure sentences in `app/domain/recommendation.py` so that T005 passes
- [X] T007 [P] Write tests in `tests/unit/test_submission.py`: unknown decision, no reasons, no rule cited, unknown rule in `cites` or text, amounts and percentages in several spellings, a passage of the instructions, extra fields, and text that is not JSON are refused with a message for each problem; durations such as "30 hari" are accepted (FR-004, FR-014, FR-019)
- [X] T008 Implement `parse_submission()` in `app/agent/submission.py` and the fixed instructions and first message in `app/agent/prompts.py` (FR-013, contracts/agent-tools.md), so that T007 passes
- [X] T009 Add `AgentRun`, `TraceStep`, and `Recommendation` with the constraints of data-model.md to `app/db/models.py`, create `app/db/migrations/versions/0004_add_agent_runs.py`, and check upgrade, downgrade, and "no difference from the models" in `tests/api/test_migrations.py`; include direct inserts that the database must refuse (a second run, an `approve` with source `system_fallback` or `replaced_by_system`)
- [X] T010 Split the evaluation step in `app/applications.py` so it can run inside a larger transaction, keeping `evaluate_application()` as it is for its callers
- [X] T011 [P] Write tests in `tests/agent/test_ai_client.py` with a fake HTTP transport for every row of the failure table in research.md section 3, the token counts, the reasoning notes, and the request that is sent (model, effort, `tool_choice`, `max_completion_tokens`, no `logprobs`)
- [X] T012 Implement the Groq client in `app/agent/ai_client.py` so that T011 passes
- [X] T013 [P] Write the in-memory bureau in `tests/agent/fakes.py` and tests in `tests/agent/test_bureau.py`: each result of contracts/bureau-client.md, an answer in the wrong shape, a slow answer, a bureau that cannot be reached, and the conversion of MCP tools into Groq function definitions without parameters (FR-002, FR-003, FR-009)
- [X] T014 Implement `app/agent/bureau.py` on top of the client of feature 002 (`app/agent/bureau_client.py`) so that T013 passes; a lost HTTP connection fails one call, not the attempt
- [X] T015 Implement the toolbox in `app/agent/tools.py`: exactly 5 tools, facts from the last successful answer, the ratio only after an active loans answer, failures as results (FR-002, FR-003, FR-005, FR-009)
- [X] T016 Implement one attempt in `app/agent/loop.py`: an answer for every tool call, invalid and cut-off answers reported back, waiting for `retry-after`, the step limit, and a result instead of an exception (FR-004, FR-019)
- [X] T017 Implement masked trace steps in `app/agent/trace.py`, and claiming, finishing, and cleaning up runs in `app/agent/runs.py` (FR-001, FR-006, FR-007, FR-010, FR-011, FR-016, FR-020, FR-021)
- [X] T018 Implement the review from start to end with at most two attempts, and the worker threads, in `app/agent/worker.py`; start and stop them in the lifespan of `app/main.py` and quiet the library loggers in `app/logging_setup.py` (FR-001, FR-012, FR-018)
- [X] T019 Add the new tables, the scripted AI stand-in, and settings that start no worker by default to `tests/conftest.py` and `tests/agent/fakes.py`

**Checkpoint**: a scripted run can be started, stored, and ended; the suites of 001 and 004 still pass.

---

## Phase 3: User Story 1 - Get a recommendation for a submitted application (Priority: P1) 🎯 MVP

**Goal**: a submitted application ends in `pending_approval` with a recommendation and a final check.

**Independent Test**: submit applications for strong-history, current-delinquency, and thin-file profiles
with the scripted stand-in, and check tool calls, recommendation, final check, and status.

- [X] T020 [US1] Write tests in `tests/agent/test_loop.py`: the three profiles; status `in_review` during the run; a different tool order, a repeated tool (last successful answer wins), and a skipped tool; the run ends at the first valid submission; the final check uses the policy that is current at that moment (US1 scenarios 1–4, FR-005, Edge Cases)
- [X] T021 [US1] Write tests in `tests/agent/test_runs.py`: order of submission, at most 2 runs at a time with simultaneous claims, no second run, the usage limit path without a run, a run that is cleaned up after twice the time limit and cannot be finished afterwards (FR-007, FR-016, FR-020, FR-021, SC-005)
- [X] T022 [US1] Write a test in `tests/agent/test_worker.py` that starts the application with a worker, submits over HTTP, and sees the recommendation without another request starting it (FR-001)

---

## Phase 4: User Story 2 - The policy always wins over the AI (Priority: P1)

**Goal**: no recommendation outside the table is ever final.

**Independent Test**: a stand-in that always recommends "approve" never gets an "approve" for an
application that fails the policy.

- [X] T023 [US2] Write tests in `tests/agent/test_guardrails.py`: approve with a failed rule, with a mismatched, unknown, or unchecked identity, and with incomplete facts; reject when every rule passes; the original decision and reasons stay on record; an obeyed injection in the purpose changes nothing (US2 scenarios 1–4, FR-008, SC-001)
- [X] T024 [US2] In the same file, check what is sent to the AI service: no NIK, birth date, or name, even when the purpose contains them; the purpose cannot close its data tag; arguments sent to a tool are refused (FR-003, FR-013)

---

## Phase 5: User Story 3 - Fail safe when something goes wrong (Priority: P1)

**Goal**: every failure ends as "refer to human" with a reason, never as "approve".

**Independent Test**: trigger each failure with the stand-in and the in-memory bureau, and check outcome
and reason.

- [X] T025 [US3] Write tests in `tests/agent/test_failures.py`: every temporary failure on both attempts and on the first only; permanent failures without a second attempt; step limit; time limit during an AI call and during a tool call; malformed submissions with and without a later valid one; a cut-off answer; plain text instead of a submission; an unknown tool; a bureau that is down or slow; an invalid policy file; an unexpected error (US3 scenarios 1–5, FR-007, FR-008, FR-009, FR-018, FR-019, SC-002)

---

## Phase 6: User Story 4 - See the full trace of a run (Priority: P2)

**Goal**: an officer reads the recommendation and every step in order.

**Independent Test**: run the agent once, retrieve the application, and compare the trace with the calls
the stand-ins received.

- [X] T026 [US4] Write tests in `tests/agent/test_trace.py`: every call once and in order over both attempts; token counts and their sum; reasoning notes; no full NIK, phone number, or name in the database, the response, or the logs; the retrieval needs an officer (US4 scenarios 1–3, FR-011, FR-012, FR-017, SC-003, SC-004)
- [X] T027 [US4] Add the recommendation, run, and trace to `app/api/schemas.py` and `app/db/repository.py` as in contracts/http-api.md, so that T026 passes (FR-017)

---

## Phase 7: Polish

- [X] T028 Run the quickstart without a key on a local server, and record the design decisions in `docs/design-notes.md`
- [X] T029 Write `notes/003-penjelasan.md` in Indonesian (gitignored)
- [X] T030 Run `uv run ruff check`, `uv run ruff format --check`, and `uv run pytest`, and record the real output in the pull request
- [ ] T031 Run section 2 of the quickstart with the real AI service and the bureau of feature 002 (needs both)
- [ ] T032 A teammate explains 5 sample applications from the trace and recommendation alone, each in under 2 minutes, and the feature owner checks the explanations (SC-006; done by the humans)

---

## Dependencies

- Phase 1, then phase 2, then the stories. US1 to US3 use the same loop and can be tested in any order.
- US4 needs the storage of phase 2 only.
- T031 needs feature 002 and a `GROQ_API_KEY`. T032 needs T031.
