# Feature Specification: Cloud Deployment and Observability

**Feature Branch**: `feat/007-cloud-deploy-observability` (spec written on `specs/roadmap`)

**Created**: 2026-11-29

**Status**: Draft

**Input**: User description: "Cloud deployment and observability. The demo must be reachable at a public URL so recruiters can try it: the lending service and the credit bureau run in the cloud with a managed database, and secrets are stored outside the code. Each agent run is traced end to end, so a reviewer can see every step, its latency, and its token use. Because the demo is public, AI usage is capped (per-visitor rate limit and a daily cost cap), and the demo explains politely when the cap is reached. The README explains the architecture with a diagram, shows a short demo, lists design decisions and known limitations, and quotes evaluation numbers only from the evaluation report."

## Clarifications

### Session 2026-11-29

- Q: How does a recruiter sign in as an officer in the public demo? → A: With one-click buttons for
  "Officer Demo A" and "Officer Demo B" on the sign-in page. The keys stay on the server, and the
  buttons give full officer actions on the demo's synthetic data.
- Q: How large is the daily AI budget of the public demo? → A: Within the AI service's free plan:
  150,000 tokens a day. The US$0.50 money limit stays as a safety net in case the plan or prices
  change. No paid AI plan is needed for the demo.
- Q: Is the public demo's data reset every day? → A: Yes. At midnight Western Indonesia Time all
  applications are removed and a clean set of example applications is restored, and the demo says
  so.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Try the whole demo from a public link (Priority: P1)

A recruiter opens the public link from the README or a CV. They submit a demo application, watch
its status change, sign in as a demo officer with one click, see the recommendation and its trace,
approve it as one officer, and disburse it as the other, all without installing anything or
asking the team for access.

**Why this priority**: the project is a portfolio. A demo that recruiters cannot open is worth
little, however good the code is.

**Independent Test**: from a browser that has never visited the demo, follow the full flow from
the public link and confirm every step works.

**Acceptance Scenarios**:

1. **Given** the public link, **When** a recruiter opens it, **Then** the applicant form and a
   short explanation of the demo appear in Indonesian, with a note that only fictional data may
   be entered.
2. **Given** the console's sign-in page in the public demo, **When** the recruiter chooses "Masuk
   sebagai Officer Demo A" (or B), **Then** they are signed in as that demo officer without typing
   a key.
3. **Given** a demo application approved by Officer Demo A, **When** the recruiter switches to
   Officer Demo B and disburses it, **Then** the disbursement succeeds, showing the four-eyes rule
   of feature 004.

---

### User Story 2 - Keep AI usage within a budget (Priority: P1)

Because anyone can open the demo, AI usage is limited per visitor and per day. When a limit is
reached, the demo explains politely in Indonesian what happened and what still works, instead of
failing or silently spending more.

**Why this priority**: without limits, one visitor or a script could use the whole AI budget or
run up a bill.

**Independent Test**: with low test limits, submit applications from one visitor until the
visitor limit is reached, then from several visitors until the daily budget is reached, and check
the messages and that no AI run starts after each limit.

**Acceptance Scenarios**:

1. **Given** a visitor who has already submitted the maximum number of applications for today,
   **When** they submit another, **Then** the form refuses it with a polite message that says when
   they can try again.
2. **Given** the daily AI budget is used up, **When** a visitor submits an application, **Then** the
   application is accepted, no AI review starts, it goes to "pending approval" with that reason
   (feature 003), and the confirmation explains politely that today's AI quota is used up and an
   officer will review it.
3. **Given** a new day begins (midnight, Western Indonesia Time), **When** a visitor submits an
   application, **Then** the AI review runs again normally.

---

### User Story 3 - Trace an agent run end to end (Priority: P2)

A team member, or a reviewer looking at the project, picks an agent run and sees every step
across all parts of the system: the AI calls, the calls to the credit bureau, the policy
evaluation, how long each took, and how many tokens each AI call used.

**Why this priority**: observability is one of the skills the project must show, and traces are
how the team finds slow or failing steps in the cloud. The demo works without them, so they come
after stories 1 and 2.

**Independent Test**: submit one application in the cloud, then open its trace in the tracing view
and confirm it shows every step of the run in order, including the bureau calls, with latency and
tokens.

**Acceptance Scenarios**:

1. **Given** a finished run in the cloud, **When** a team member opens its trace in the tracing
   view, **Then** every AI call, tool call, and bureau request appears as one connected trace with
   its duration, and every AI call shows its token counts.
2. **Given** any trace, **When** it is inspected, **Then** every NIK and phone number in it shows
   only its last 4 digits.
3. **Given** a run that was referred to a human because of a failure, **When** its trace is opened,
   **Then** the failing step is marked and its error is shown.

---

### User Story 4 - Deploy a new version safely (Priority: P2)

A team member deploys the current version of the project to the cloud by following the documented
steps. All secrets (the AI service key, the bureau access key, the demo officers' keys, and the
database credentials) come from a secret store, never from the code, the repository, or the
deployed package. The bureau can be reached only by the lending service.

**Why this priority**: the public demo must be kept up to date without leaking secrets, but the
demo can be set up once by hand before this is polished.

**Independent Test**: deploy from a clean checkout by following the documented steps, then search
the repository, the deployed package, and the logs for any secret value.

**Acceptance Scenarios**:

1. **Given** a clean checkout of the main branch, **When** a team member follows the deployment
   steps, **Then** both the lending service and the credit bureau run in the cloud and share a
   managed database where needed.
2. **Given** a deployed demo, **When** someone calls the credit bureau directly without its access
   key, **Then** the call is refused (feature 002).
3. **Given** a secret is changed in the secret store, **When** the services restart, **Then** they
   use the new value with no code change.
4. **Given** data stored before a deployment, **When** a new version is deployed, **Then** the
   data is still there.

---

### User Story 5 - Understand the project from the README (Priority: P2)

A recruiter or interviewer reads the README and understands what the project does, how its parts
fit together, how to try it, which design decisions were made, what its limits are, and how well
the agent scored, with every number taken from the evaluation report.

**Why this priority**: most recruiters read the README before, or instead of, trying the demo.

**Independent Test**: give the README to someone who has not seen the project and ask them to
explain the architecture and the agent's measured results; then check every number against the
latest evaluation report.

**Acceptance Scenarios**:

1. **Given** the README, **When** a reader opens it, **Then** it contains the public link, an
   architecture diagram, a short demo (animation or video), a summary of design decisions with a
   link to the design notes, a list of known limitations, how to run it locally, and the
   evaluation results.
2. **Given** an evaluation number in the README, **When** a reader follows its reference, **Then**
   the latest evaluation report (feature 005) shows the same value, date, and model.

---

### Edge Cases

- The demo has been idle and starts slowly: the first page may take longer, but it loads without
  an error.
- Many visitors arrive at once: visitor limits and the daily budget still hold, and no run starts
  beyond the budget.
- A visitor tries to get around the visitor limit, for example by clearing their browser: the limit
  is a protection, not a guarantee, and the daily budget still caps total AI use.
- The AI service itself refuses because of its own rate limit before the daily budget is reached:
  the run follows feature 003 (retry once, then refer to a human).
- The daily budget runs out in the middle of a run: the run finishes, and the budget may be
  exceeded by at most that one run.
- A visitor enters what looks like real personal data despite the warning: it is shown masked like
  all identifiers and is removed by the daily demo reset.
- The tracing view is unavailable: the demo keeps working, and the trace inside the console
  (feature 003) is still complete.
- A visitor opens yesterday's status link after the daily reset: the page says the application is
  no longer available because demo data is reset every day.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The applicant form, the applicant status page, and the officer console MUST be
  reachable at one public secure web address.
- **FR-002**: The lending service and the credit bureau MUST run in the cloud as separate services.
  The bureau MUST be reachable only with its access key (feature 002), and its address MUST NOT be
  linked from the public pages.
- **FR-003**: Stored data MUST live in a managed database and MUST survive restarts and new
  deployments.
- **FR-004**: Every secret (the AI service key, the bureau access key, the demo officers' keys, and
  the database credentials) MUST come from a secret store. A secret MUST NOT appear in the code,
  the repository, the deployed package, or the logs.
- **FR-005**: Deploying a new version MUST follow documented, repeatable steps from the main
  branch, started by a team member.
- **FR-006**: Each visitor MUST be limited to a number of submitted applications per day (initially
  3). Beyond the limit, the form MUST refuse new submissions with a polite Indonesian message that
  says when they can try again.
- **FR-007**: The demo MUST keep a daily AI budget, counted from the token usage recorded by feature
  003 and priced as in feature 005, in both tokens and money (initially 150,000 tokens and US$0.50
  at list prices, whichever is reached first). The day starts at midnight Western Indonesia Time.
- **FR-008**: When the daily budget is used up, new agent runs MUST NOT start. Applications MUST
  still be accepted and MUST follow the "AI usage limit" path of feature 003, and the confirmation
  and status page MUST explain this politely in Indonesian.
- **FR-009**: The usage counters MUST survive restarts and deployments. The visitor limit and the
  daily budget values MUST be changeable without changing program code.
- **FR-010**: Every agent run in the cloud MUST be traced end to end in a tracing view: one
  connected trace per run, containing every AI call, tool call, and bureau request, with
  durations and the token counts of every AI call, linked to the application.
- **FR-011**: Traces in the tracing view MUST mask NIKs and phone numbers to their last 4 digits,
  like the trace in the console.
- **FR-012**: The public demo's sign-in page MUST offer one-click sign-in as each of two demo
  officers, "Officer Demo A" and "Officer Demo B". Their keys MUST stay in the secret store and
  MUST NOT appear in the README or the page.
- **FR-013**: The applicant form in the public demo MUST tell visitors in Indonesian to enter only
  fictional data and that demo data is reset every day.
- **FR-014**: Every day at midnight Western Indonesia Time, the demo's stored data MUST be reset:
  all applications are removed and a clean set of example applications is restored.
- **FR-015**: The README MUST contain the public link, an architecture diagram, a short demo
  (animation or video), a summary of design decisions linking to the design notes, the known
  limitations, how to run the project locally, and the evaluation results. Every evaluation
  number MUST come from the latest report of feature 005 and cite its date and model.

### Key Entities

- **Deployment**: one version of the project running in the cloud: its source version, time, and
  who started it.
- **Secret**: a value kept in the secret store (AI service key, bureau access key, demo officer
  keys, database credentials).
- **Usage Counter**: the day's AI token use and its price, and each visitor's number of
  submissions that day.
- **Trace**: the end-to-end record of one agent run in the tracing view, with its steps,
  durations, and token counts.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A recruiter who has never seen the project completes the full demo flow from the
  public link in under 5 minutes without help.
- **SC-002**: On no day does the AI usage exceed the daily budget by more than the usage of one
  agent run.
- **SC-003**: 100% of agent runs in the cloud have an end-to-end trace with every step's duration
  and every AI call's token counts.
- **SC-004**: Zero secret values are found in the repository, the deployed package, or a sample of
  one day of the demo's logs.
- **SC-005**: For 95% of visits, the first page loads within 10 seconds after the demo has been
  idle, and within 2 seconds otherwise.
- **SC-006**: Running the demo costs at most US$5 per month at demo traffic.
- **SC-007**: 100% of the evaluation numbers in the README match the latest evaluation report.
- **SC-008**: A team member deploys a new version by following the documented steps in under 30
  minutes.

## Assumptions

- Out of scope: a custom domain, alerting and on-call, automatic deployment on every merge,
  several environments (only one public demo), load testing beyond the demo's traffic, and a
  dashboard of costs.
- The cloud platform, the managed database provider, the secret store, and the tracing tool are
  chosen in the plan (AGENTS.md section 7 names the cloud platform).
- A visitor is recognised without accounts, for example by their network address. The visitor
  limit is a protection against casual misuse; the daily budget is the real cap.
- The initial daily budget is set below the AI service's free daily limit, so the provider's own
  limit is rarely the first one reached, and the demo needs no paid AI plan. The budget can be
  raised later without code changes once the evaluation (feature 005) shows the real token use
  per run.
- The daily reset removes all applications and restores the example ones. Evaluation reports are
  not affected because they live in the repository.
- Demo officers A and B exist only in the public demo. Their sign-in buttons give access to the
  demo's synthetic data only.
- The console's own trace (feature 003) stays the main way for an officer to see a run; the
  tracing view adds the cross-service timing for the team and reviewers.
