---
description: "Task list for feature 002, Credit Bureau over MCP"
---

# Tasks: Credit Bureau over MCP

**Input** [Spec](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md),
[tool contract](contracts/mcp-tools.md), [transport contract](contracts/transports.md), and
[quickstart](quickstart.md).

Tests precede their implementations. Use `[P]` only for work that can proceed independently on
separate files. Each story is tested before moving to the next.

## Phase 1: Setup

- [ ] T001 Create the bureau package marker in `mcp_bureau/__init__.py` and prepare the `app/agent/`, `tests/unit/`, and `tests/integration/` paths from `plan.md`. Let 001 provide the shared package markers and root project setup.
- [ ] T002 Verify the pinned standalone environment in `specs/002-credit-bureau-mcp/quickstart.md` can import MCP, Pydantic, httpx2, Uvicorn, and pytest with Python 3.12. Record any setup correction in the quickstart before adding code.

## Phase 2: Foundational work

The validated fixture model, test inputs, and data loader support all three lookups.

- [ ] T003 Write fixture validation tests in `tests/unit/test_bureau_lookup.py` for duplicate NIKs, invalid input types and bounds, inconsistent loan and thin-file records, reserved delays, and safe startup errors for malformed fixtures. Include the highest current overdue days accepted by 001 and the first value above its limit.
- [ ] T004 Implement strict typed records in `mcp_bureau/models.py` per data-model.md `CreditProfile.nik`, data-model.md `CreditProfile.registered_name`, data-model.md `CreditProfile.category`, data-model.md `CreditProfile.report`, data-model.md `CreditProfile.active_loans`, and data-model.md `CreditProfile.delay_seconds`. Implement the snapshot per data-model.md `CreditReport.score`, data-model.md `CreditReport.thin_file`, data-model.md `CreditReport.file_age_months`, data-model.md `CreditReport.late_payments_24m`, data-model.md `CreditReport.worst_delinquency_days_24m`, and data-model.md `CreditReport.report_date`. Implement loans per data-model.md `ActiveLoan.lender`, data-model.md `ActiveLoan.outstanding_balance_rp`, data-model.md `ActiveLoan.monthly_installment_rp`, data-model.md `ActiveLoan.status`, and data-model.md `ActiveLoan.current_days_overdue`.
- [ ] T005 Load and index the validated `mcp_bureau/profiles.json` once during startup through `mcp_bureau/lookup.py`. Enforce uniqueness per data-model.md `CreditProfile.nik` and compatible totals per data-model.md `ActiveLoanList.total_monthly_installments_rp`. Add minimal synthetic profiles with a regular file, a thin file, past and current delinquency, and each reserved behavior for the story tests. Expand the complete fixture in US6.

## Phase 3: US1 — Verify an applicant's identity (P1)

A lookup distinguishes a match, an unknown NIK, a mismatch, and invalid input. Verify using
the lookup directly with valid, normalized, and rejected identities.

- [ ] T006 [US1] Write tests in `tests/unit/test_bureau_lookup.py` for exact identity match, letter case, redundant whitespace, punctuation, spelling and word-boundary mismatches, unknown NIK, malformed NIK, and missing or blank name. Check reserved profiles do not bypass validation or identity matching. Exercise their behavior with the delay controlled in the test.
- [ ] T007 [US1] Implement validated inputs, Unicode name normalization per data-model.md `CreditProfile.registered_name`, and the identity lookup in `mcp_bureau/lookup.py`. Produce stable safe result messages and no data on failure per `specs/002-credit-bureau-mcp/contracts/mcp-tools.md`.
- [ ] T008 [US1] Implement the common reserved behaviors in `mcp_bureau/lookup.py` after identity matching, including `temporarily_unavailable` and the async delay read from data-model.md `CreditProfile.delay_seconds`. Keep normal lookups independent of the delayed call.

## Phase 4: US2 — Get an applicant's credit report (P1)

The report contains the stored metrics and clearly identifies a thin file. Verify regular
and thin reports plus mismatch and unknown outcomes without needing the loans tool.

- [ ] T009 [US2] Write report tests in `tests/unit/test_bureau_lookup.py` for complete dated snapshots, null-score thin files, missing profiles, and mismatches. Compare values to explicit expectations (FR-004, FR-005, FR-007).
- [ ] T010 [US2] Implement the credit-report lookup in `mcp_bureau/lookup.py` using the common identity and failure handling. Serialize only the report fields defined in `specs/002-credit-bureau-mcp/contracts/mcp-tools.md`.

## Phase 5: US3 — List an applicant's active loans (P1)

A caller receives all active loans, exact monthly totals, and the highest current delinquency.
Verify empty, overdue, multi-loan, and past-delinquency results independently.

- [ ] T011 [US3] Write active-loan tests in `tests/unit/test_bureau_lookup.py` for zero loans, one overdue loan, three and five loans, whole-rupiah amounts, the total, and the maximum current overdue days. Include a response at the upper days-overdue limit accepted by 001. Verify historical delinquency stays separate and a mismatch returns no loan data (FR-006, FR-016).
- [ ] T012 [US3] Implement the active-loan response in `mcp_bureau/models.py` and `mcp_bureau/lookup.py` per data-model.md `ActiveLoanList.loans`, data-model.md `ActiveLoanList.total_monthly_installments_rp`, and data-model.md `ActiveLoanList.max_current_days_overdue`. Sum with `Decimal` and return JSON integers for rupiah.

## Phase 6: US4 — Discover and call the bureau through MCP (P2)

A lending-side client uses the same operations over stdio and Streamable HTTP. Verify discovery,
round-trip results, per-request authorization, and caller deadlines without a Groq key.

- [ ] T013 [P] [US4] Write stdio process tests in `tests/integration/test_bureau_stdio.py`. Discover exactly three tools and call all three through `app/agent/bureau_client.py`, checking advertised schemas and typed results (SC-003). Check invalid arguments and recovery in a subsequent call. Simulate a missing or invalid structured reply and verify the adapter reports an invalid response. Assert stdout is usable as MCP protocol output.
- [ ] T014 [P] [US4] Write loopback tests in `tests/integration/test_bureau_http.py`. Verify startup refuses a missing key and that HTTP 401 precedes request handling for missing and wrong keys. Discover and call all three tools through `app/agent/bureau_client.py` with valid authorization (SC-003). Verify adapter errors for authorization and connection failures. Assert the default 10-second adapter deadline expires on the reserved slow call while a normal call completes.
- [ ] T015 [US4] Register the three tools and input/output schemas in `mcp_bureau/server.py` with the verified SDK 2.3.0 low-level callbacks. Validate tool input inside the callback and return the structured envelopes from `specs/002-credit-bureau-mcp/contracts/mcp-tools.md`.
- [ ] T016 [US4] Serve the stateless `/mcp` app and add the constant-time bearer check in `mcp_bureau/server.py`. Refuse HTTP startup without the configured key, pass lifespan events through, and return the safe HTTP 401 before reading the body per `specs/002-credit-bureau-mcp/contracts/transports.md`.
- [ ] T017 [US4] Add the bureau launcher in `mcp_bureau/__main__.py` with stdio as the default and explicit HTTP host and port options. Keep diagnostic output on stderr and initialize the validated fixture once per process.
- [ ] T018 [US4] Implement the lending adapter in `app/agent/bureau_client.py` using SDK-managed stdio and HTTP contexts. Discover and call all three tools, validate structured replies, set the 10-second default per call, and keep transport failures, authorization errors, and malformed replies distinct from successful lookups (SC-003).

## Phase 7: US5 — Keep identifiers out of bureau logs (P2)

Verify one safe audit record for each tool call, including successful, rejected, and delayed
calls, plus each HTTP authorization refusal. Scan for applicant names, full NIKs, and keys.

- [ ] T019 [P] [US5] Extend `tests/integration/test_bureau_stdio.py` to capture formatted stderr logs for matches, missing profiles, invalid arguments, mismatches, and delayed or cancelled calls. Check one event per lookup, zero for discovery, masked well-formed NIKs, null for missing or malformed NIKs, and the absence of full NIKs and names (FR-015, SC-004).
- [ ] T020 [P] [US5] Extend `tests/integration/test_bureau_http.py` to check authorized lookup events and zero lookup audit events for authorized discovery. Verify one sanitized event with a null NIK per authorization refusal. Scan the captured log for full NIKs, names, and bearer keys (FR-015, FR-017, SC-004).
- [ ] T021 [US5] Emit one audit record in `mcp_bureau/server.py` for every call that reaches a bureau tool handler and for each HTTP authorization refusal. Record capability or `http`, masked well-formed NIK or null, result or cancellation, UTC time, and duration. Keep raw requests, arguments, and keys out of logs per `specs/002-credit-bureau-mcp/data-model.md`.

## Phase 8: US6 — Pick test profiles from a catalog (P3)

Developers can choose cases with expected values for all three capabilities. Verify each
case against the server and check every minimum category count from the spec.

- [ ] T022 [P] [US6] Write fixture coverage tests in `tests/unit/test_bureau_lookup.py` for all categories, unique NIKs, reserved cases, mismatch entries, and rule boundary values. Check the catalog contains each profile and its expected outcomes (FR-010–FR-012, SC-005).
- [ ] T023 [P] [US6] Write catalog, recovery, and timing checks in `tests/integration/test_bureau_stdio.py`. Compare all catalog replies for all three tools, using a deadline above 11 seconds for the slow case. Send at least 100 negative calls followed by a valid lookup. Measure at least 100 non-slow calls spanning successful and negative results and assert that at least 95% return within one second (SC-001, SC-002, SC-006).
- [ ] T024 [US6] Expand `mcp_bureau/profiles.json` to the category counts and fixed snapshots in `specs/002-credit-bureau-mcp/data-model.md`. Include the four policy boundaries and both reserved cases.
- [ ] T025 [US6] Write `mcp_bureau/catalog.json` with separately specified outcomes for every profile and at least three mismatches. Include the records, aggregate values, and delays that callers can verify against the live MCP responses.

## Phase 9: Polish and shared packaging

- [ ] T026 [P] Record the rationale for the SDK transport, access check, fixture, and audit design in `docs/design-notes.md`.
- [ ] T027 [P] Write the Indonesian interview notes in `notes/002-penjelasan.md` with the implementation flow, key files, production trade-offs, five questions and answers, and one exercise. Keep the file gitignored.
- [ ] T028 Run `specs/002-credit-bureau-mcp/quickstart.md` and verify deterministic results, access refusals, privacy, and the timing target. Preserve the measured output for the PR description.
- [ ] T029 After 001 merges, integrate the verified runtime pins into `pyproject.toml` and `uv.lock`. Check that the `tests/` suite and `.github/workflows/ci.yml` cover the new bureau tests along with 001.
- [ ] T030 Run the final Ruff lint, format check, and pytest commands from `specs/002-credit-bureau-mcp/quickstart.md`. Record the actual outputs and evidence against SC-001–SC-007 before the convergence review.

## Dependencies and execution order

- Finish T001–T005 before implementing the stories. Finish and validate the three lookup
  stories before wiring the transports.
- US4 uses the lookup outcomes from US1–US3. US5 verifies dispatch and authorization added
  in US4. US6 checks the catalog against the complete tool surface.
- T013 and T014 use separate files once T012 is complete. T019 and T020 can also run together
  after US4. T022 and T023 can be prepared independently after US5. T026 and T027 have no
  shared file and can run together.
- Standalone development and verification through T028 can run while 001 is in review.
  T029 and the full-suite gate in T030 use the shared packaging baseline from 001.

## Implementation strategy

The first independently testable slice is the identity lookup after setup and foundation.
Add reports and loans in separate checkpoints. The MCP milestone is reached when a process
client can discover and call all three, while the complete feature also requires access logs,
catalog verification, and the shared-suite checks. Review this task list and run
`speckit-analyze` before implementing. Run `speckit-converge` before opening the feature PR.
