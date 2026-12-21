# Feature Specification: Credit Bureau over MCP

**Feature Branch**: `feat/002-credit-bureau-mcp` (spec written on `specs/roadmap`)

**Created**: 2026-11-25

**Status**: Draft

**Input**: User description: "Credit bureau over MCP. The lender needs each applicant's credit history from an external credit bureau. Build a mock credit bureau that behaves like an external provider and exposes two capabilities through the Model Context Protocol: get a credit report (score on a 300–850 scale, credit file age, number of late payments, worst delinquency in days) and list active loans (lender, outstanding balance, monthly installment, status). It holds about 30 synthetic profiles covering strong history, thin file (no history), past delinquency, current delinquency, high existing debt, and identity mismatch (the name does not match the NIK). An unknown NIK returns a clear "not found" result instead of crashing. Every request is logged with a masked NIK. The lending system must be able to use these capabilities as tools. Out of scope: integration with a real bureau and any scoring model."

## Clarifications

### Session 2026-11-25

- Q: Does the bureau offer a separate identity check, in addition to the credit report and the
  active loans list? → A: Yes. A third capability, "verify identity", answers whether a name
  matches the NIK. The credit report and the active loans list still refuse on a mismatch.
- Q: Must the bureau require an access key when it is reached over a network, and in which
  feature is that built? → A: Yes, built in this feature. Over a network, a request without the
  correct key is refused. Local use on the same machine needs no key.
- Q: Besides the "temporarily unavailable" profile, is there a profile that answers too slowly?
  → A: Yes. One reserved profile answers only after a delay longer than the lending system's
  waiting time, so timeouts can be tested reliably.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Verify an applicant's identity (Priority: P1)

The lending system asks the bureau whether a full name matches the person registered for a NIK.
The bureau answers "match" or "identity mismatch" without revealing the registered name, or "not
found" when it has no file for the NIK.

**Why this priority**: lending to someone who uses another person's NIK is the first fraud to
stop, and the AI agent's identity check (feature 003) depends on this answer.

**Independent Test**: verify every catalog profile with its registered name and every identity
mismatch case with its mismatching name, and compare the answers with the catalog.

**Acceptance Scenarios**:

1. **Given** a regular profile, **When** its identity is verified with the registered name, or
   the same name with different letter case, extra spaces, or punctuation, **Then** the bureau
   answers "match" as long as the name still has the same word boundaries.
2. **Given** an identity mismatch case, **When** its NIK is verified with the mismatching name,
   **Then** the bureau answers "identity mismatch", and the answer does not contain the
   registered name.
3. **Given** a well-formed NIK with no file, **When** its identity is verified, **Then** the bureau
   answers "not found".

---

### User Story 2 - Get an applicant's credit report (Priority: P1)

The lending system asks the bureau for the credit report of an applicant, giving the applicant's
NIK and full name. The bureau answers with the report: credit score, credit file age, number of
late payments, and worst delinquency. When the bureau has a file for the NIK but no credit
history, it says so clearly instead of inventing a score. When it has no file for the NIK, or the
name does not match the NIK, it says that clearly instead of failing.

**Why this priority**: the credit score and delinquency history feed the lending policy (feature
001, rules R4 and R5) and the AI recommendation (feature 003). Without the report, credit rules can
never be evaluated.

**Independent Test**: request the report for one profile of every category in the profile catalog
and compare each answer with the catalog's expected result.

**Acceptance Scenarios**:

1. **Given** a profile with a strong credit history, **When** the report is requested with its NIK
   and registered name, **Then** the bureau returns a score between 300 and 850, the credit file
   age in months, the number of late payments, and the worst delinquency in days, all equal to the
   catalog values.
2. **Given** a thin-file profile, **When** the report is requested, **Then** the bureau returns a
   "thin file" report with no credit score, a credit file age of 0, and no late payments.
3. **Given** a NIK that is well-formed but has no file at the bureau, **When** the report is
   requested, **Then** the bureau returns a clear "not found" result and keeps serving later
   requests.
4. **Given** a profile's NIK with a name that does not match its registered name, **When** the
   report is requested, **Then** the bureau returns an "identity mismatch" result and no credit
   data.

---

### User Story 3 - List an applicant's active loans (Priority: P1)

The lending system asks the bureau for the applicant's active loans, giving the NIK and full name.
For each active loan the bureau returns the lender, outstanding balance, monthly installment,
status, and days currently overdue. It also states the total monthly installments and the highest
number of days any active loan is currently overdue, which the lending policy needs.

**Why this priority**: existing installments drive the debt-service ratio (feature 001, rule R3)
and current overdue days drive the delinquency rule (R5). Both are as essential as the report.

**Independent Test**: request the active loans for profiles with no loans, one loan, and several
loans, including an overdue loan, and compare the lists and totals with the catalog.

**Acceptance Scenarios**:

1. **Given** a high-existing-debt profile with three active loans, **When** its active loans are
   requested, **Then** the bureau returns all three loans with their lender, outstanding balance,
   monthly installment, and status, plus the total monthly installments, equal to the catalog.
2. **Given** a current-delinquency profile with one loan 45 days overdue, **When** its active loans
   are requested, **Then** that loan has status "overdue" with 45 days overdue, and the highest
   current days overdue is 45.
3. **Given** a profile with no active loans (for example, a thin file), **When** its active loans
   are requested, **Then** the bureau returns an empty list, a total of Rp0, and 0 days overdue.
4. **Given** an unknown NIK or a name that does not match the NIK, **When** active loans are
   requested, **Then** the bureau returns the same "not found" or "identity mismatch" result as
   for the credit report.

---

### User Story 4 - Use the bureau as tools of the AI agent (Priority: P2)

The lending system's AI agent connects to the bureau, discovers its three capabilities with their
names, descriptions, and inputs, and calls them as tools while preparing a recommendation, the
same way it would use any external provider.

**Why this priority**: the project must show that an AI agent can use an external provider over the
Model Context Protocol (MCP). Stories 1 to 3 can be tested without the agent, so this story
follows them.

**Independent Test**: connect to the bureau as a client, list its capabilities, and call each one
for a strong-history profile without using any knowledge of the bureau's internal data.

**Acceptance Scenarios**:

1. **Given** a client connected to the bureau, **When** it asks which capabilities exist, **Then**
   it gets exactly three, "verify identity", "get credit report", and "list active loans", each
   with a description and a definition of its inputs.
2. **Given** that list, **When** the lending system calls each capability through its bureau
   client, **Then** the call returns the same result as a direct request.

Feature 003 verifies the recommendation agent discovers and calls these same capabilities.

---

### User Story 5 - Keep identifiers out of the bureau's logs (Priority: P2)

An operator reads the bureau's audit log and can see each lookup attempt and network access
refusal, with its capability, masked NIK when available, result type, time, and duration. The
log contains neither full NIKs nor applicant names.

**Why this priority**: lookup requests carry applicant identifiers, so the request log is a
likely place for identity numbers to leak (constitution principle III).

**Independent Test**: run all requests of the test suite, including invalid and unknown ones, and
scan the bureau's log for full NIKs and applicant names.

**Acceptance Scenarios**:

1. **Given** a lookup with a well-formed NIK, **When** the bureau logs it, **Then** the entry shows
   only the last 4 digits and omits the applicant's name.
2. **Given** a lookup with a missing or malformed NIK, or a network access refusal, **When** the
   bureau logs it, **Then** the entry leaves the NIK empty and omits the applicant's name.
3. **Given** a mix of lookup attempts, network access refusals, and successful capability discovery,
   **When** the audit log is reviewed, **Then** each lookup attempt and refusal has exactly one
   entry, and discovery adds zero lookup audit entries.

---

### User Story 6 - Pick test profiles from a catalog (Priority: P3)

A developer or the evaluation suite (feature 005) picks a profile for each scenario from a
documented catalog that lists every profile's NIK, registered name, category, and expected
results, including the names to use for identity mismatch cases.

**Why this priority**: the profiles exist to make tests and evaluations repeatable. A catalog
prevents guessing which NIK means what, but the bureau works without it.

**Independent Test**: for every catalog entry, call every capability and confirm the answers
match the entry.

**Acceptance Scenarios**:

1. **Given** the catalog, **When** a developer looks for a "past delinquency" profile, **Then** they
   find at least four, each with its expected report and loans.
2. **Given** an identity mismatch case in the catalog, **When** any capability is called with its
   NIK and the catalog's mismatching name, **Then** the bureau returns "identity mismatch".

---

### Edge Cases

- A malformed NIK (not exactly 16 digits, contains letters or spaces, or does not start with "00")
  returns an "invalid request" result that names the problem, not "not found".
- A missing or empty name returns "invalid request".
- Names that differ only in letter case, punctuation, or redundant whitespace match when their
  word boundaries agree. Joining or splitting words or changing their spelling is a mismatch.
- A past-delinquency profile has a worst delinquency above 30 days but no loan overdue today, so
  its highest current days overdue is 0.
- A profile can hold up to five active loans; all of them are listed.
- The same request repeated gives the same answer every time.
- One reserved profile makes the bureau answer with a "temporarily unavailable" result, and another
  answers only after a long delay, so the lending system's handling of provider errors and
  timeouts can be tested.
- Many requests in a row, or requests for many different unknown NIKs, never stop the bureau from
  answering.
- A network request with a missing or wrong access key is refused as "unauthorized", even when the
  NIK and name are valid, and reveals nothing about the profile.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The bureau MUST behave like an external provider: it holds its own data, runs
  separately from the lending system, and is reachable only through its three capabilities.
- **FR-002**: The bureau MUST offer its capabilities over the Model Context Protocol (MCP), so any
  MCP client, including the lending system's AI agent, can discover and call them.
- **FR-003**: The bureau MUST offer exactly three capabilities: "verify identity", "get credit
  report", and "list active loans". Each MUST take a NIK and a full name and MUST have a
  description and a definition of its inputs and results that an AI agent can read.
- **FR-004**: A credit report MUST contain the credit score (300–850), the credit file age in
  months, the number of late payments in the last 24 months, the worst delinquency in days in the
  last 24 months, and the date of the report.
- **FR-005**: For a thin-file profile, the report MUST be marked "thin file" and MUST have no
  credit score, a credit file age of 0, no late payments, and a worst delinquency of 0 days.
- **FR-006**: Each active loan MUST contain the lender's name, the outstanding balance, the monthly
  installment, the status ("current" or "overdue"), and the days currently overdue (0 when
  current). The list MUST also state the total monthly installments and the highest current days
  overdue across the loans.
- **FR-007**: Every answer MUST be one of these result types: "match" (verify identity only),
  "found" (credit report or active loans), "not found", "identity mismatch", "invalid request",
  "unauthorized", or "temporarily unavailable". Every result other than "found" MUST carry a
  plain message and MUST NOT carry credit data.
- **FR-008**: A well-formed NIK with no file MUST return "not found". The bureau MUST keep
  answering after any request, whatever its input.
- **FR-009**: When the name does not match the name registered for the NIK, every capability MUST
  return "identity mismatch". To compare names, ignore letter case and punctuation, trim leading
  and trailing whitespace, and collapse consecutive internal whitespace into a single space.
  Require the resulting names to match exactly. The bureau MUST NOT reveal the registered name
  in any answer.
- **FR-010**: The bureau MUST hold about 30 synthetic profiles, with at least:
  - 8 strong history;
  - 4 thin file;
  - 4 past delinquency (worst delinquency above 30 days, nothing overdue today);
  - 4 current delinquency (a loan more than 30 days overdue today);
  - 4 high existing debt (total monthly installments of at least Rp4,000,000, so that with an
    income of Rp10,000,000 any new loan exceeds the 40% debt-service ratio limit of feature 001);
  - 3 borderline (a value exactly at or one step from a limit of feature 001, such as a score of
    600 or 599, or 30 or 31 days overdue);
  - 1 temporarily unavailable;
  - 1 slow answer (answers only after the delay stated in the catalog, which is longer than the
    lending system's waiting time in feature 003).

  At least 3 identity mismatch cases MUST be defined as a profile's NIK paired with a mismatching
  name.
- **FR-011**: Every profile MUST use a NIK of exactly 16 digits starting with "00" and a synthetic
  name. NIKs MUST be unique.
- **FR-012**: The profile catalog MUST list, for every profile and mismatch case, the NIK, the
  name to use, the category, and the expected result of every capability.
- **FR-013**: Answers MUST be deterministic: the same NIK and name always give the same answer.
- **FR-014**: Profiles MUST be changeable by editing the bureau's dataset, without changing
  program code.
- **FR-015**: The bureau MUST write one audit entry for every request that reaches a bureau
  capability, including invalid arguments and cancellations, and for every network access refusal.
  Each entry MUST include the capability or access boundary, the result type, the time, the
  duration, and a NIK field. Show only the last 4 digits of a well-formed NIK. Leave the field
  empty for a missing or malformed NIK and for access refusals, where the request body stays
  unread. Capability discovery and protocol operations outside a bureau capability are outside
  this audit count. Logs MUST NOT contain full NIKs or applicant names.
- **FR-016**: Money amounts MUST be whole rupiah.
- **FR-017**: When the bureau is reached over a network, it MUST refuse every request that does
  not carry the correct access key with an "unauthorized" result, without running any capability,
  and MUST log the refusal like any other request. Local use on the same machine MUST NOT need a
  key. The key MUST be set outside the program code and the repository.

### Key Entities

- **Credit Profile**: the bureau's file for one person: NIK, registered name, category, credit
  history (score, file age, late payments, worst delinquency), and active loans.
- **Credit Report**: the answer of "get credit report" for one profile, marked "thin file" when
  there is no history.
- **Active Loan**: one loan the person is still repaying: lender, outstanding balance, monthly
  installment, status, and days currently overdue.
- **Identity Check**: the answer of "verify identity": "match" or "identity mismatch", never the
  registered name.
- **Lookup Result**: the answer to one request: its result type, a message, and the credit data
  when the type is "found".
- **Request Log Entry**: one logged request: capability, masked NIK, result type, time, and
  duration.
- **Profile Catalog**: the documented list of profiles and identity mismatch cases with their
  expected results.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of catalog entries return exactly the catalog's expected result for every
  capability.
- **SC-002**: In a run of at least 100 requests with unknown, malformed, or mismatching inputs,
  100% receive a clear result other than "found" or "match", and the bureau answers every later
  request.
- **SC-003**: The lending system's bureau client discovers all three capabilities and completes
  an identity check, a credit report, and an active loans lookup for an applicant with no manual
  step. Feature 003 repeats the check through the recommendation agent.
- **SC-004**: Zero full NIKs and zero applicant names are found in the bureau's log after the
  complete test run.
- **SC-005**: Every category in FR-010 has at least its minimum number of profiles.
- **SC-006**: 95% of requests, not counting the reserved slow profile, are answered within 1
  second on a developer laptop.
- **SC-007**: 100% of network requests without the correct access key are refused, and none of
  them returns credit data.

## Assumptions

- All data is synthetic. The bureau imitates a provider and is not a real credit bureau. Scores are
  fixed values in the profiles; no scoring model computes them.
- Out of scope: integration with a real bureau, any scoring model, adding profiles while the bureau
  is running, and any user interface.
- The lending system derives the credit information of feature 001 from the bureau's answers: the
  score feeds rule R4, the highest current days overdue feeds R5, and the total monthly
  installments feed R3.
- The bureau checks identity by comparing names only. Birth date and other identity checks are out
  of scope.
- Report data is static, so "the last 24 months" and "days currently overdue" are stored values,
  not recalculated from today's date.
- The access key is a single shared secret between the lending system and the bureau. Feature 007
  stores it as a deployment secret; this feature only requires that it is set outside the code.
- An identity mismatch returns no credit data, the way a real bureau refuses to share a file when
  the identity does not match.
