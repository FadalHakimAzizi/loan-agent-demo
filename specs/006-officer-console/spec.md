# Feature Specification: Officer Console

**Feature Branch**: `feat/006-officer-console` (spec written on `specs/roadmap`)

**Created**: 2026-11-29

**Status**: Draft

**Input**: User description: "Officer console. Loan officers need a simple web console: a list of applications filterable by status; an application detail page showing applicant data with masked identifiers, the recommendation and its reasons, every policy check, and the full agent trace; approve and reject actions with a note; and a disburse action for approved loans. It also has a simple applicant form to submit a demo application. It must be comfortable to use on a laptop screen, and every action must show a clear success or error message."

## Clarifications

### Session 2026-11-29

- Q: In which language are the console's labels, menus, and messages? → A: Indonesian throughout,
  matching the Indonesian rule reasons and recommendations. Rule names and identifiers stay as
  they are.
- Q: Can a visitor see the status of the application they submitted? → A: Yes. The confirmation
  links to a status page that opens only with the application's random reference and shows the
  status with a short Indonesian message, without internal details such as the recommendation,
  reasons, or trace.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Review applications and their recommendations (Priority: P1)

A signed-in loan officer opens the console, filters the list to "pending approval", and opens an
application. The detail page shows the applicant's data with the NIK masked, the recommendation
and its reasons, whether the system replaced the AI's recommendation, the injection flag, every
policy check with its reason, the calculated installment and debt-service ratio, the full agent
trace, and the status history.

**Why this priority**: the officer decides, and features 001 to 005 produce everything the
officer needs. Without this page the officer cannot see any of it.

**Independent Test**: with applications in every status already stored, sign in as an officer,
filter by each status, and open one application of each kind (approved by the AI, replaced by the
system, failed run) to check that every required part is shown.

**Acceptance Scenarios**:

1. **Given** applications in several statuses, **When** the officer filters by "pending
   approval", **Then** only those applications are listed, newest first, each with its short
   identifier, applicant name, amount, tenor, status, recommendation, and submission time.
2. **Given** an application whose AI recommendation was replaced by the system, **When** the
   officer opens it, **Then** the page shows the final recommendation, the AI's original
   recommendation and reasons, and the replacement reason.
3. **Given** an application, **When** the officer opens its trace, **Then** every AI call and tool
   call appears in order, grouped by attempt, with duration, result, and token counts for AI
   calls, and NIKs and phone numbers shown masked.
4. **Given** an application that is still "in review", **When** the officer keeps its page open,
   **Then** the page updates by itself to show the recommendation once the run ends.

---

### User Story 2 - Approve or reject with a note (Priority: P1)

From the detail page of an application in "pending approval", the officer approves or rejects it,
with an optional note. When the final policy check did not pass, the page warns that approving is
a policy exception and that a note is required. After each action the officer sees a clear
success or error message, and the page shows the new status.

**Why this priority**: making the decision is the officer's main job, and feature 004 provides
the rules this page must follow.

**Independent Test**: approve one application with a passing check, try to approve one with a
failing check without and then with a note, and reject one, checking the messages and the new
status each time.

**Acceptance Scenarios**:

1. **Given** an application in "pending approval" whose final check passed, **When** the officer
   approves it, **Then** a success message appears and the status shows "approved".
2. **Given** an application whose final check did not pass, **When** the officer opens the approve
   action, **Then** a warning says that approving is a policy exception and needs a note, and
   approving without a note shows an error message and changes nothing.
3. **Given** an application that another officer decided a moment earlier, **When** this officer
   submits a decision from the old page, **Then** an error message explains that the status has
   already changed, and the page shows the current status.

---

### User Story 3 - Disburse an approved loan safely (Priority: P1)

From the detail page of an approved application, an officer other than the approver presses
"disburse". The console makes sure that pressing the button twice, or repeating it after a slow
response, never pays twice. The officer who approved the loan sees why they cannot disburse it.

**Why this priority**: disbursement moves money, so the console must not create risks that the
rules of feature 004 do not catch, such as a double click.

**Independent Test**: as the approving officer, check that disbursement is not offered and why;
as another officer, press "disburse" several times quickly and confirm exactly one disbursement
is recorded and one success message is shown.

**Acceptance Scenarios**:

1. **Given** an application approved by officer A, **When** officer B presses "disburse", **Then**
   a success message shows the disbursement reference and the status shows "disbursed".
2. **Given** that application, **When** officer A opens it, **Then** the disburse action is not
   available, with an explanation that a different officer must disburse it.
3. **Given** an approved application, **When** officer B presses "disburse" several times quickly,
   **Then** exactly one disbursement is recorded.
4. **Given** a disbursement request that times out on the officer's side, **When** the officer
   presses "disburse" again from the same page, **Then** the console repeats the same request and
   no second disbursement is created.

---

### User Story 4 - Submit a demo application (Priority: P2)

A demo visitor, such as a recruiter trying the project, opens the applicant form, fills it in or
picks a ready-made demo applicant, and submits it. They get a confirmation in Indonesian with the
application's reference, and the application then appears in the officer console.

**Why this priority**: the demo needs a way to create applications without technical tools, but
the officer stories work with applications created in other ways, so this story comes second.

**Independent Test**: as a visitor without signing in, submit one application by hand and one by
picking a demo applicant, and check the confirmation and that both appear in the console.

**Acceptance Scenarios**:

1. **Given** the applicant form, **When** a visitor fills in every field correctly and submits,
   **Then** a confirmation in Indonesian shows the application's reference.
2. **Given** the form, **When** the visitor picks a demo applicant (for example "riwayat kredit
   baik" or "sedang menunggak"), **Then** the form is filled with that synthetic applicant's data,
   which the visitor can still change before submitting.
3. **Given** a field with an invalid value, such as a NIK that does not start with "00", **When**
   the visitor submits, **Then** an error message in Indonesian appears next to that field, and
   the other entered values are kept.
4. **Given** a confirmation, **When** the visitor opens its status link, **Then** they see the
   current status with a short Indonesian message (for example "Sedang ditinjau" or "Menunggu
   persetujuan petugas"), and no recommendation, reasons, policy checks, or trace.

---

### User Story 5 - Sign in as a demo officer (Priority: P2)

An officer opens the console, enters their officer identity and their own secret key once, and
works until they sign out or close the browser. Everything except the applicant form requires
signing in.

**Why this priority**: the officer actions need the identity and key of feature 004, but asking
for them on every action would make the console tiring to use.

**Independent Test**: try to open the list without signing in, sign in with a wrong key, sign in
correctly, act, and sign out, checking what is allowed at each step.

**Acceptance Scenarios**:

1. **Given** a visitor who has not signed in, **When** they open the list or a detail page,
   **Then** they are asked to sign in and no applicant data is shown.
2. **Given** an officer identity with a wrong key, **When** the officer signs in, **Then** an error
   message appears and nothing else is shown.
3. **Given** a signed-in officer, **When** they sign out, **Then** the console forgets their
   identity and key, and the list needs a new sign-in.

---

### Edge Cases

- The list is empty, or a filter matches nothing: the console says so instead of showing an empty
  table.
- An application identifier that does not exist is opened: a clear "not found" page appears.
- A guessed or altered reference is used on the applicant status page: the same "not found" page
  appears, revealing nothing about other applications.
- Applicant text (name or purpose) contains page markup or script: it is shown as plain text and
  never changes the page.
- A very long purpose or a trace with many steps: the page stays readable; long trace outputs are
  shortened with a way to see them in full.
- The connection fails during an action: the console shows an error message and does not claim
  success; repeating a disbursement reuses its original request.
- A NIK or phone number inside the purpose or a note is shown masked, like every other one in the
  console.
- An application went straight to "pending approval" because the AI usage limit was reached: the
  detail page says that no AI review took place and why.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The console MUST list applications newest first, 20 per page, with a filter for every
  status of feature 004 and an "all" choice. Each row MUST show the short identifier, applicant
  name, amount, tenor, status, final recommendation, and submission time.
- **FR-002**: The detail page MUST show the applicant data with the NIK masked, the final
  recommendation with its reasons and source, the AI's original recommendation and the replacement
  or failure reason when there is one, the injection flag (feature 005), every policy evaluation
  with each rule's result, compared value, threshold, and reason, the installment and debt-service
  ratio, the status history, and the decision and disbursement when they exist.
- **FR-003**: The detail page MUST show the full agent trace in order, grouped by attempt, with
  each step's kind, masked input and output, result, duration, and token counts for AI calls.
  Long outputs MUST be shortened, with a way to see them in full.
- **FR-004**: While an application is "in review", its detail page MUST update by itself at least
  every 10 seconds until the run ends.
- **FR-005**: For an application in "pending approval", the console MUST offer approve and reject
  actions with a note field of at most 500 characters. When the final check did not pass, it MUST
  warn that approving is a policy exception and that a note is required.
- **FR-006**: For an approved application, the console MUST offer the disburse action only to an
  officer other than the approver, and MUST tell the approver why it is not available.
- **FR-007**: When the detail page of an approved application opens, the console MUST create one
  idempotency key for it and MUST use that same key for every press of "disburse" and every retry
  from that page, so double clicks and retries never create a second disbursement.
- **FR-008**: After every action, the console MUST show a clear success message or an error
  message that says what went wrong, using the refusal messages of feature 004, and MUST then show
  the current status.
- **FR-009**: The console MUST show only the actions that the current status allows.
- **FR-010**: The applicant form MUST collect every field of feature 001, MUST be usable without
  signing in, and MUST show the confirmation and all error messages in Indonesian. Invalid fields
  MUST be marked next to the field, keeping the other values.
- **FR-011**: The applicant form MUST offer a choice of ready-made synthetic demo applicants, one
  for each main bureau category of feature 002, that fills in the form.
- **FR-012**: Every page except the applicant form and the applicant status page MUST require
  signing in with an officer identity and that officer's own secret key (feature 004). Signing out
  MUST forget them.
- **FR-013**: Every NIK and phone number shown anywhere in the console MUST be masked to its last 4
  digits.
- **FR-014**: Applicant text and officer notes MUST always be shown as plain text and MUST never be
  treated as part of the page.
- **FR-015**: Every page MUST be usable on a laptop screen of 1366 × 768 or larger without
  sideways scrolling, and every action MUST be usable with the keyboard.
- **FR-016**: The applicant confirmation MUST link to an applicant status page that opens only with
  the application's random reference (feature 001). It MUST show the reference, the submission
  time, the amount, the tenor, and the current status with a short Indonesian message, and MUST
  NOT show the recommendation, reasons, policy checks, trace, NIK, or data of any other
  application.

### Key Entities

- **Console Session**: a signed-in officer's identity and key, kept until sign-out or the browser
  closes.
- **Application List Row**: the summary of one application shown in the list.
- **Demo Applicant**: a ready-made synthetic applicant that fills the form, linked to a bureau
  profile of feature 002.
- **Applicant Status View**: what a visitor sees with an application's reference: reference,
  submission time, amount, tenor, and status message.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An officer using the console for the first time finds a pending application and
  records a decision in under 2 minutes (checked with 3 people who did not build it).
- **SC-002**: 100% of actions show a success or error message, and the message appears within 2
  seconds in the demo environment.
- **SC-003**: Zero full NIKs or phone numbers appear on any console page in the test run.
- **SC-004**: Pressing "disburse" 10 times quickly creates exactly one disbursement.
- **SC-005**: Every page is usable at 1366 × 768 with no sideways scrolling.
- **SC-006**: A demo visitor submits an application with a demo applicant in under 1 minute.
- **SC-007**: In 100% of tests, applicant text that contains page markup is shown as plain text.
- **SC-008**: Zero recommendations, reasons, policy checks, or trace entries appear on the
  applicant status page in the test run.

## Assumptions

- Out of scope: managing officers, dashboards and statistics, exporting data, editing an
  application, phone and tablet layouts, and notifications.
- The console uses the rules of features 001 to 005 and adds no business rules of its own. When
  the console and a rule disagree, the rule wins and the console shows its message.
- The console and the applicant form are in Indonesian. Rule names (R1–R7), product names, and
  identifiers stay as they are.
- Demo officer identities and their keys come from feature 004. How recruiters get demo officer
  access in the public demo is decided in feature 007.
- The page refreshes on a timer while a run is in progress; there is no instant push of updates.
- The AI's own reasoning notes, when the trace holds them, are shown collapsed inside the trace,
  masked like everything else.
