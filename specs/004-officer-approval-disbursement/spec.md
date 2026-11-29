# Feature Specification: Officer Approval and Safe Disbursement

**Feature Branch**: `feat/004-officer-approval-disbursement` (spec written on `specs/roadmap`)

**Created**: 2026-11-25

**Status**: Draft

**Input**: User description: "Officer approval and safe disbursement. A loan officer reviews applications in "pending approval" and approves or rejects each one, optionally with a note; the decision, the officer, and the time are recorded. Only approved applications can be disbursed. Every disbursement request carries an idempotency key: repeating the same request never creates a second disbursement, and a request with a different key for an already disbursed loan is refused. Invalid transitions, such as approving a rejected application or disbursing a pending one, are refused with a clear message. The full status history of every application is kept. For the demo, an officer is identified by a simple officer identity, with no full login system. Out of scope: real payments."

## Clarifications

### Session 2026-11-25

- Q: May an officer approve an application that does not pass the policy? → A: Yes, but only with
  a note, and the decision is marked as a policy exception. This covers both failed rules and
  "incomplete" cases such as a thin file or an unavailable bureau.
- Q: May the officer who approved a loan also disburse it? → A: No. The disbursement must come
  from a different officer than the one who approved (the four-eyes rule).
- Q: Does each officer have their own secret key, or do all officers share one? → A: Each officer
  has their own key, and the system checks that the key belongs to the officer named in the
  request, so one person cannot act as two officers.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Approve or reject a pending application (Priority: P1)

A loan officer looks at an application in "pending approval", with its recommendation and policy
results from features 001 and 003, and approves or rejects it, optionally with a note. The system
records the decision, the officer, the time, and the note, and moves the application to
"approved" or "rejected".

**Why this priority**: a human decision before money moves is the project's second core promise
(constitution principle II). Nothing can be disbursed until this exists.

**Independent Test**: create applications in "pending approval", approve some and reject others
as a known officer, and check the new status, the recorded decision, and the status history.

**Acceptance Scenarios**:

1. **Given** an application in "pending approval" whose final policy check passed, **When** an
   officer approves it with the note "Dokumen lengkap", **Then** the application is "approved",
   and the decision, officer, time, and note are recorded.
2. **Given** an application in "pending approval", **When** an officer rejects it without a note,
   **Then** the application is "rejected", and the decision, officer, and time are recorded.
3. **Given** an application in "pending approval" whose final policy check did not pass, **When**
   an officer approves it without a note, **Then** the approval is refused with a message saying a
   note is required to approve against the policy.
4. **Given** the same application, **When** the officer approves it with a note explaining why,
   **Then** the application is "approved" and the decision is marked as a policy exception.

---

### User Story 2 - Disburse an approved loan exactly once (Priority: P1)

An officer other than the one who approved the loan requests its disbursement with an
idempotency key, a unique value chosen for that one request. The system records a simulated
disbursement for the approved amount and moves the application to "disbursed". If the same
request arrives again, for example after a network timeout, the system returns the first result
instead of paying twice.

**Why this priority**: paying a loan twice is the most expensive mistake a lender can make, and
retries after timeouts make it likely without idempotency.

**Independent Test**: send the same disbursement request several times, at once and one after
another, and confirm exactly one disbursement exists and every response describes that one.

**Acceptance Scenarios**:

1. **Given** an application approved by officer A, **When** officer B requests disbursement with
   key K1, **Then** one disbursement is recorded for the approved amount, with the officer, time,
   key, and a disbursement reference, and the application is "disbursed".
2. **Given** that disbursement, **When** the same request with key K1 is sent again, **Then** no
   new disbursement is created and the response repeats the original result.
3. **Given** a disbursed application, **When** a request with a different key K2 arrives, **Then**
   it is refused with a message that the loan is already disbursed.
4. **Given** an approved application, **When** two requests with different keys arrive at the same
   moment, **Then** exactly one disbursement is created and the other request is refused.
5. **Given** key K1 already used for one application, **When** it is used to disburse a different
   application, **Then** the request is refused with a message that the key belongs to another
   request.
6. **Given** an application approved by officer A, **When** officer A requests its disbursement,
   **Then** the request is refused with a message that a different officer must disburse it, and
   nothing changes.

---

### User Story 3 - Refuse actions that do not fit the current status (Priority: P2)

Any action that does not fit the application's current status (approving a rejected application,
rejecting a disbursed one, disbursing a pending one) is refused with a clear message that names the
current status and the actions allowed from it. Nothing changes.

**Why this priority**: the status rules are what keep money safe, but stories 1 and 2 already
cover the normal path, so the full set of refusals comes second.

**Independent Test**: for every status, try every action, and compare each outcome with the
transition table.

**Acceptance Scenarios**:

1. **Given** a rejected application, **When** an officer tries to approve it, **Then** the request
   is refused, the message says the application is "rejected" and no action is allowed, and
   nothing changes.
2. **Given** an application in "pending approval", **When** an officer requests disbursement,
   **Then** the request is refused with a message that only approved applications can be
   disbursed.
3. **Given** an application "in review", **When** an officer tries to approve or reject it,
   **Then** the request is refused until the agent run has ended.

---

### User Story 4 - See the full status history (Priority: P2)

Anyone reviewing an application sees every status it has had, in order, with the time, who or what
caused each change (the system, the AI agent, or a named officer), and any note.

**Why this priority**: auditors and officers need to reconstruct what happened to a loan. The
history adds no new action, so it follows the actions themselves.

**Independent Test**: take an application through every status to "disbursed", and confirm the
history lists every change once, in order, with its actor and time.

**Acceptance Scenarios**:

1. **Given** a disbursed application, **When** it is retrieved, **Then** its history shows
   "submitted", "in review", "pending approval", "approved", and "disbursed" in order, each with
   time and actor.
2. **Given** a refused request, **When** the history is retrieved, **Then** the refused request
   added no status change.

---

### User Story 5 - Act only as a known officer (Priority: P2)

Every approval, rejection, and disbursement request names the officer who makes it and carries
that officer's own secret key. Requests without a known officer identity, or with a missing key or
a key that belongs to another officer, are refused. Applicants and the AI agent can never approve,
reject, or disburse.

**Why this priority**: recording "who decided" is meaningless if anyone can claim to be an
officer. The demo keeps it simple, without a full login system.

**Independent Test**: send decision and disbursement requests with a known officer and their own
key, an unknown officer, no officer, no key, and another officer's key, and confirm only the
first is accepted.

**Acceptance Scenarios**:

1. **Given** a request with an officer identity that is not in the list of demo officers, **When**
   it is sent, **Then** it is refused and nothing changes.
2. **Given** a request with a known officer identity but without a key, **When** it is sent,
   **Then** it is refused and nothing changes.
3. **Given** a request that names officer B but carries officer A's key, **When** it is sent,
   **Then** it is refused and nothing changes.

---

### Edge Cases

- Two officers act on the same pending application at the same moment: only the first decision
  counts; the second is refused because the status has already changed.
- The same officer approves an application that is already "approved": refused with a message
  that it is already approved.
- A disbursement request without an idempotency key, or with a key that is empty or longer than
  100 characters, is refused before anything happens.
- A repeated disbursement request with key K1 arrives while the first one with K1 is still being
  processed: no second disbursement is created, and the response says the request with this key
  is still in progress and can be repeated later.
- A note longer than 500 characters is refused. A note containing a NIK or phone number is stored
  as written and masked in logs.
- An application that went straight to "pending approval" because the AI usage limit was reached
  (feature 003) can be approved or rejected like any other.
- A disbursed or rejected application is final; no action changes it.

## Requirements *(mandatory)*

### Status transitions

| From | To | Caused by |
|---|---|---|
| submitted | in review | the system, when the agent run starts (feature 003) |
| submitted | pending approval | the system, when the AI usage limit prevents a run (feature 003) |
| in review | pending approval | the system, when the agent run ends (feature 003) |
| pending approval | approved | an officer's approval |
| pending approval | rejected | an officer's rejection |
| approved | disbursed | an officer's disbursement request |

Every other change is refused. "Rejected" and "disbursed" are final.

### Functional Requirements

- **FR-001**: An officer MUST be able to approve or reject an application in "pending approval",
  with an optional note of at most 500 characters. The system MUST record the decision, the
  officer, the time, and the note.
- **FR-002**: Approving an application whose final policy check (feature 003) did not pass, or
  whose identity was not confirmed, MUST require a note, and the decision MUST be marked as a
  policy exception.
- **FR-003**: Only an application in "approved" MUST be disbursable. This rule MUST hold for every
  path into the system, not only for the normal one, so that no stored disbursement can ever
  belong to an application that was not approved.
- **FR-004**: Every disbursement request MUST carry an idempotency key of 1 to 100 characters
  chosen by the requester. A request without a valid key MUST be refused.
- **FR-005**: A disbursement request whose key was already used for the same application MUST NOT
  create a new disbursement and MUST return the original result.
- **FR-006**: A disbursement request with a new key for an application that is already disbursed
  MUST be refused with a message that the loan is already disbursed.
- **FR-007**: A key already used for one application MUST be refused for any other application.
- **FR-008**: Concurrent disbursement requests for the same application MUST result in at most one
  disbursement.
- **FR-009**: A disbursement MUST record the approved amount (the requested amount of the
  application), the officer, the time, the idempotency key, and a unique disbursement reference.
  No real money moves.
- **FR-010**: Status changes MUST follow the transition table. Any other request MUST be refused
  without changing anything, with a message that names the current status and the actions allowed
  from it.
- **FR-011**: The system MUST keep the full status history of every application: each change with
  the previous status, the new status, the time, the actor (system, AI agent, or officer
  identity), and the note if any. The history MUST be append-only.
- **FR-012**: Retrieving an application (feature 001) MUST include its status history, its
  decision, and its disbursement when they exist.
- **FR-013**: Every approval, rejection, and disbursement request, and every retrieval of an
  application's full details (recommendation, policy checks, trace, history), MUST carry a known
  officer identity and the secret key of that officer. A request with an unknown identity, a
  missing key, or a key that belongs to another officer MUST be refused without changing or
  revealing anything. The only view without an officer key is the applicant status view of
  feature 006.
- **FR-014**: Applicants and the AI agent MUST NOT be able to approve, reject, or disburse.
- **FR-015**: Officer notes MUST be treated as data, and NIKs and phone numbers in them MUST be
  masked in logs (same rule as feature 001).
- **FR-016**: A disbursement request from the officer who approved the application MUST be refused
  with a message that a different officer must disburse it (four-eyes rule).

### Key Entities

- **Officer**: a known demo officer, identified by an officer identity from a fixed list, with
  their own secret key.
- **Decision**: an officer's approval or rejection of one application: decision, officer, time,
  note, and whether it is a policy exception.
- **Disbursement**: the simulated payout of one approved application: amount, officer, time,
  idempotency key, and disbursement reference. At most one per application.
- **Idempotency Record**: a used key, the application it belongs to, and the result returned for
  it.
- **Status Change**: one entry of the status history: previous status, new status, time, actor,
  and note.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a test of at least 100 disbursement requests, including repeated keys and
  simultaneous requests, zero applications have more than one disbursement.
- **SC-002**: Zero disbursements exist for applications that were never approved, across all
  tests.
- **SC-003**: 100% of the changes not listed in the transition table are refused with a message
  that names the current status.
- **SC-004**: 100% of status changes appear in the history with time and actor, and no history
  entry is ever changed or removed.
- **SC-005**: 100% of decision and disbursement requests without a known officer identity and that
  officer's own key are refused.
- **SC-006**: An officer completes an approval, rejection, or disbursement in a single action and
  sees the result within 2 seconds.
- **SC-007**: 100% of disbursement requests from the approving officer are refused.

## Assumptions

- Out of scope: real payments, bank account details, notifications to applicants, a login system,
  partial approvals or changes to the amount, and reversing a disbursement.
- Officers come from a fixed list of demo officers. Each officer's secret key is set outside the
  program code and the repository; feature 007 stores the keys as deployment secrets.
- The approved amount is always the requested amount.
- Any known officer may approve or reject any application. A disbursement must come from a
  different officer than the approver, so the demo has at least two officers.
- Decisions are final: an approval or rejection cannot be undone, and a disbursed loan stays
  disbursed.
- Idempotency keys and status histories are kept for as long as the application exists.
- The final policy check and identity result used by FR-002 come from feature 003. When no final
  check exists (no run took place because of the AI usage limit, or the run ended without a valid
  submission), the policy is treated as not passed, so approval needs a note.
