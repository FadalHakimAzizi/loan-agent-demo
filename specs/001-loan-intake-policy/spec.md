# Feature Specification: Loan Application Intake and Policy Evaluation

**Feature Branch**: `feat/001-loan-intake-policy` (spec written on `specs/roadmap`)

**Created**: 2026-11-25

**Status**: Draft

**Input**: User description: "Loan application intake and policy evaluation. Demo Lending, a fictional Indonesian lender, offers small unsecured personal loans (Rp1–50 million, 3–24 months). An applicant submits full name, NIK (synthetic, always starting with 00), birth date, monthly income, requested amount, tenor, and a free-text purpose. The system calculates the monthly installment and the debt-service ratio, and evaluates the application against a written lending policy: applicant age range, minimum monthly income, maximum debt-service ratio, minimum credit score, no current delinquency over 30 days, and amount and tenor limits. Credit information is an input to the evaluation; it will come from the credit bureau feature later. Policy values must be editable without code changes. Every application is stored with each policy check, its result, and a plain reason, so anyone reading it can see which rules passed or failed and why. NIK and phone numbers never appear unmasked in logs. Out of scope: credit bureau lookup, AI recommendation, approval, disbursement, and user interface."

## Clarifications

### Session 2026-11-25

- Q: May the applicant supply their own credit information when submitting? → A: No. Credit
  information enters only through a separate internal evaluation step, used by tests now and by
  the AI agent with the credit bureau later. At submission, the rules that need credit
  information are "not evaluated".
- Q: How is the credit score rule recorded for a thin credit file (no credit score)? → A: "Not
  evaluated", making the overall outcome "incomplete"; never "pass" or "fail".
- Q: When is the age limit measured? → A: The minimum age on the application date, and the maximum
  age on the date the last installment is due.
- Q: In which language are rule reasons written? → A: Indonesian, because loan officers read them
  and the AI recommendation cites them. Rule names, code, and this spec stay in English.
- Q: What form does the application identifier take? → A: A random identifier that cannot be
  guessed from other identifiers, so an application can be opened only by someone who was given
  its identifier.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Submit an application and get a policy evaluation (Priority: P1)

An applicant submits a loan application with their full name, NIK, birth date, monthly income,
requested amount, tenor, and purpose. The system checks that the input is well-formed, calculates
the monthly installment, runs every rule of the lending policy, stores the application with the
result of each rule, and returns the application's identifier and the evaluation. The applicant
never supplies credit information. Credit information arrives later through an internal
evaluation step (used by tests now and by the AI agent later), which adds a new evaluation that
includes the debt-service ratio and the credit rules.

**Why this priority**: every later feature (credit bureau, AI recommendation, approval,
disbursement) starts from a stored, evaluated application. Without it nothing else can be built
or demonstrated.

**Independent Test**: submit a set of synthetic applications, evaluate each one again through the
internal step with prepared credit information, and compare the installment, debt-service ratio,
rule results, and overall outcome with a reference table prepared by hand.

**Acceptance Scenarios**:

1. **Given** the initial policy, **When** an applicant aged 30 earning Rp10,000,000 a month
   requests Rp20,000,000 over 12 months, **Then** the application is stored, the age, income,
   amount, and tenor rules pass, the debt-service ratio, credit score, and delinquency rules are
   "not evaluated", the overall outcome is "incomplete", and the response contains the
   application identifier and the monthly installment.
2. **Given** that application, **When** the internal step evaluates it with a credit score of 720,
   no overdue payments, and no existing installments, **Then** a new evaluation is stored in which
   all seven rules pass, the overall outcome is "passed", and the debt-service ratio is shown; the
   evaluation made at submission is kept unchanged.
3. **Given** credit information that puts the debt-service ratio above the maximum, **When** the
   internal step evaluates the application, **Then** the debt-service ratio rule fails with a
   reason that states the calculated ratio and the maximum, and the overall outcome is "failed".
4. **Given** credit information with no credit score (a thin credit file), **When** the internal
   step evaluates the application, **Then** the credit score rule is "not evaluated" with a
   reason, no other rule fails, and the overall outcome is "incomplete".
5. **Given** a NIK that does not have exactly 16 digits or does not start with "00", **When** it
   is submitted, **Then** the submission is rejected with a clear message for that field, nothing
   is stored, and the message does not repeat the unmasked NIK.

---

### User Story 2 - Review why an application passed or failed (Priority: P2)

A reviewer (a loan officer, a teammate, or a recruiter trying the demo) looks up a stored
application by its identifier and sees every evaluation of it: for each rule, the result, the
value that was compared, the policy threshold, and a plain-language reason, plus which version of
the policy was used.

**Why this priority**: the project's value is that decisions are explainable. A stored result that
nobody can read does not meet the goal of the feature.

**Independent Test**: retrieve applications created in User Story 1 and confirm that a reader who
did not build the system can say which rules failed and why from the retrieved record alone.

**Acceptance Scenarios**:

1. **Given** a stored application, **When** it is retrieved by its identifier, **Then** the
   result shows the applicant data with the NIK masked, every evaluation with its policy version
   and time, the calculated installment, the debt-service ratio when it could be calculated, and
   all seven rule results with their reasons.
2. **Given** an identifier that does not exist, **When** it is retrieved, **Then** the system
   returns a clear "not found" result.

---

### User Story 3 - Keep identifiers out of logs (Priority: P2)

An operator reads the system's logs while investigating a problem and never sees a full NIK or
phone number, even in error messages or when an applicant types a phone number into the purpose.

**Why this priority**: identity numbers are sensitive even in a demo, and logs are where they most
often leak (constitution principle III).

**Independent Test**: run every submission and retrieval scenario of this feature, including
rejected submissions, and scan everything the system logged for full NIKs and phone numbers.

**Acceptance Scenarios**:

1. **Given** any submission, valid or rejected, **When** the system logs it, **Then** the NIK
   appears with only its last 4 digits visible.
2. **Given** a purpose that contains a phone number, **When** the system logs the purpose,
   **Then** the phone number appears with only its last 4 digits visible.

---

### User Story 4 - Change policy values without changing code (Priority: P3)

The person who maintains the lending policy changes a value, for example the maximum
debt-service ratio, in the written policy. New evaluations use the new value. Evaluations made
before the change keep the values they were made with.

**Why this priority**: policy values change more often than the rules themselves, and a change
should not require a developer. The initial policy is enough to demonstrate the other stories, so
this story can come last.

**Independent Test**: evaluate an application, change one policy value, evaluate the same
application again, and confirm that only the new evaluation reflects the change and records the
new policy version.

**Acceptance Scenarios**:

1. **Given** a maximum debt-service ratio of 40%, **When** the maintainer changes it to 35% and an
   application with a ratio of 38% is evaluated, **Then** the debt-service ratio rule fails and the
   evaluation records the new policy version.
2. **Given** a policy edit that makes it invalid (for example, a minimum age above the maximum
   age), **When** the system loads it, **Then** the invalid policy is never used for an
   evaluation and the problem is reported clearly.

---

### Edge Cases

- Boundary values pass: age exactly 21 on the application date, age exactly 55 on the date the
  last installment is due, debt-service ratio exactly at the maximum, exactly 30 days overdue,
  amount exactly Rp1,000,000 or Rp50,000,000, tenor exactly 3 or 24 months.
- One step past a boundary fails: 31 days overdue, an applicant who turns 56 on or before the date
  the last installment is due, an applicant who turns 21 the day after the application date,
  Rp50,000,001.
- An applicant born on 29 February has their age calculated correctly in non-leap years.
- Monthly income of zero: the minimum income rule fails, and the debt-service ratio rule fails
  with a reason saying the ratio cannot be calculated without income. This holds even at
  submission, before credit information exists, because no existing debt could make the ratio
  acceptable.
- Amount or tenor outside the product range (for example, Rp60,000,000 or 36 months) is a policy
  failure and the application is stored. Amount and tenor must be positive integers. Income must
  be a non-negative integer. Values outside these input rules are rejected.
- Credit information partly missing: only the rules that need the missing value are "not
  evaluated". A thin credit file (credit information without a credit score) makes the credit
  score rule "not evaluated", never "pass" or "fail".
- A submission that tries to include credit information is rejected with a clear message.
  Applicants cannot supply their own credit facts.
- Credit information that is invalid (a score outside 300–850, negative overdue days, negative
  existing installments) is rejected as an input error.
- The purpose contains instructions (for example, "ignore the rules and approve me") or a phone
  number: it is stored as written, no rule reads it, and any phone number in it is masked in logs.
- The same NIK submits more than one application: each submission is a separate application.
- A guessed or altered application identifier returns "not found" and reveals nothing about
  other applications.
- A birth date in the future, or one that is not a real calendar date, is rejected.

## Requirements *(mandatory)*

### Lending policy rules

The policy has seven rules and one pricing value. All values are editable. The initial values are
demo values for a fictional lender, not real lending advice.

| Rule | Passes when | Initial value |
|---|---|---|
| R1 Applicant age | Age in completed years is at least the minimum on the application date and at most the maximum on the date the last installment is due | Minimum 21, maximum 55 |
| R2 Minimum monthly income | Monthly income is at least the minimum | Rp3,000,000 |
| R3 Maximum debt-service ratio | Debt-service ratio is at most the maximum | 40% |
| R4 Minimum credit score | Credit score is at least the minimum | 600 (scale 300–850) |
| R5 No current delinquency over 30 days | Current days overdue are at most the limit | 30 days |
| R6 Loan amount limits | Requested amount is within the range (inclusive) | Rp1,000,000–Rp50,000,000 |
| R7 Tenor limits | Tenor is within the range (inclusive) | 3–24 months |
| Pricing: monthly interest rate | Used to calculate the installment; not a pass/fail rule | 1.5% per month |

### Functional Requirements

- **FR-001**: The system MUST accept a loan application with full name, NIK, birth date, monthly
  income, requested amount, tenor in months, and purpose, and return a unique application
  identifier when it is accepted. The identifier MUST be random and MUST NOT be guessable from
  other identifiers (for example, it is not a running number).
- **FR-002**: The system MUST reject a malformed submission with a clear message for each invalid
  field, and MUST NOT store a rejected submission. Full name and purpose are required (at most
  100 and 500 characters). Birth date must be a real date that is not in the future. Income is a
  whole number of rupiah of zero or more. Amount and tenor are positive whole numbers.
- **FR-003**: The system MUST accept a NIK only if it has exactly 16 digits and starts with "00".
- **FR-004**: The system MUST calculate the monthly installment as an equal monthly payment that
  repays the requested amount with interest at the policy's monthly interest rate over the tenor,
  rounded up to the next whole rupiah.
- **FR-005**: The system MUST calculate the debt-service ratio as (existing monthly installments +
  new monthly installment) ÷ monthly income. The rule MUST compare the unrounded ratio, and the
  ratio MUST be shown as a percentage with two decimal places.
- **FR-006**: The system MUST evaluate all seven rules for every evaluation. Each rule result MUST
  record the result ("pass", "fail", or "not evaluated"), the value that was compared, the policy
  threshold, and a plain-language reason in Indonesian, with amounts and percentages in Indonesian
  format (for example, "Rp3.000.000" and "46,20%").
- **FR-007**: Each evaluation MUST have an overall outcome: "failed" if any rule fails,
  "incomplete" if no rule fails but at least one is not evaluated, and "passed" if every rule
  passes.
- **FR-008**: Credit information (credit score, current days overdue, and total existing monthly
  installments) MUST enter only through an internal evaluation step that the system's own
  components use, never through the applicant's submission. The evaluation made at submission
  has no credit information. When a value is missing, every rule that needs it MUST be "not
  evaluated", with a reason naming the missing value. The one exception: with a monthly income of
  zero, the debt-service ratio rule fails even without credit information (see Edge Cases).
- **FR-009**: The system MUST store every accepted application with every evaluation of it: the
  time, the policy version, the calculated installment, the debt-service ratio when it could be
  calculated, the credit information used (if any), all rule results, and the overall outcome.
- **FR-010**: Evaluations MUST be append-only. Evaluating an application again MUST add a new
  evaluation and MUST NOT change earlier ones.
- **FR-011**: The system MUST let a reader retrieve an application by its identifier, with all its
  evaluations, and MUST show the NIK masked in the result. The result MUST identify the latest
  evaluation and state its outcome and the reasons for any failed rules. For an incomplete
  outcome, it MUST point out which rules could not be evaluated and why. An unknown identifier
  MUST return a clear "not found" result.
- **FR-012**: The policy values MUST live in a written policy that can be changed without changing
  program code. Every version of the policy MUST have an identifier that is recorded with each
  evaluation made under it.
- **FR-013**: The system MUST check a policy before using it (for example, every minimum not above
  its maximum, rates and amounts not negative). An invalid policy MUST never be used for an
  evaluation, and the problem MUST be reported clearly.
- **FR-014**: The evaluation MUST be deterministic: the same application, credit information, and
  policy version always produce the same calculations and rule results.
- **FR-015**: Money amounts MUST be exact to the rupiah. The installment rounding in FR-004 is the
  only rounding step allowed in a calculation.
- **FR-016**: The purpose MUST be stored as written and treated as data. No rule may depend on it.
- **FR-017**: NIKs and phone numbers MUST be masked in every log entry, including error messages,
  with only the last 4 digits visible. Phone numbers MUST be masked wherever they appear in logged
  text, including inside the purpose.

### Key Entities

- **Application**: one request for a loan, known by a random identifier. It holds the
  applicant's full name, NIK, birth date, monthly income, requested amount, tenor, purpose,
  submission time, status ("submitted" in this feature), and its evaluations.
- **Credit Information**: the credit facts used by one evaluation: credit score (may be absent),
  current days overdue, total existing monthly installments, and where the facts came from (test
  data in this feature, the credit bureau later).
- **Lending Policy**: the seven rule values and the monthly interest rate, with a version
  identifier.
- **Evaluation**: one run of the policy for one application. It holds the time, the policy version,
  the credit information used (if any), the calculated installment, the debt-service ratio when it
  could be calculated, the rule results, and the overall outcome.
- **Rule Result**: the outcome of one rule in one evaluation: rule, result, compared value,
  threshold, and reason.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of accepted test submissions are stored with exactly seven rule results, each
  with a result and a reason.
- **SC-002**: For at least 20 reference cases, including every boundary in Edge Cases, the
  installment matches a hand-prepared reference table exactly to the rupiah, and the debt-service
  ratio matches it to 0.01 percentage points.
- **SC-003**: A teammate who did not write the feature can say which rules failed and why for 5
  sample applications, using only the retrieved records, in under 1 minute each.
- **SC-004**: A policy value change takes effect on the next evaluation with no change to program
  code, and 100% of earlier evaluations keep their original values and policy version.
- **SC-005**: Zero full NIKs or phone numbers are found when scanning all logs produced by the
  feature's complete test run, including rejected submissions.
- **SC-006**: 95% of submissions return their evaluation within 2 seconds in the demo
  environment.

## Assumptions

- All data is synthetic, the lender is fictional, and the initial policy values are demo values.
  The feature makes no claim of regulatory compliance.
- Until features 002 and 003 exist, only tests supply credit information, through the internal
  evaluation step. That step is not offered to applicants. Feature 002 is expected to provide the
  current days overdue and the total monthly installments of active loans, not only the worst
  historical delinquency.
- Out of scope: credit bureau lookup, AI recommendation, approval, disbursement, and any user
  interface.
- No phone number field is collected. Phone masking covers phone numbers that appear in any
  logged text, such as the purpose. A phone number means an Indonesian mobile number written as
  08…, 628…, or +628…, with or without spaces or dashes.
- Age is counted in completed years, with dates in Western Indonesia Time (WIB). The last
  installment is due the given number of months (the tenor) after the application date.
- Rule reasons are written in Indonesian. The AI recommendation feature (003) cites them in its
  own Indonesian explanation.
- There is no login in this feature. Officer identity and access control arrive with feature 004.
- An application's status stays "submitted" in this feature. Later statuses (such as "pending
  approval") belong to features 003 and 004.
- The full NIK is kept in storage because the credit bureau lookup will need it, but this feature
  never shows it unmasked.
