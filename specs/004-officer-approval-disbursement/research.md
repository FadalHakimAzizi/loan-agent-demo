# Research: Officer Approval and Safe Disbursement

Phase 0 of the plan. No item is left as NEEDS CLARIFICATION.

## Context7 library IDs used

| Library | Context7 ID | What was checked |
|---|---|---|
| SQLAlchemy | `/sqlalchemy/sqlalchemy` (served 2.1.6; we use 2.1.9) | composite `ForeignKeyConstraint` in `__table_args__`; `with_for_update(nowait=True)`; `execution_options(populate_existing=True)` |
| pydantic-settings | `/pydantic/pydantic-settings` | a `dict` field is read from the environment as JSON; invalid JSON raises `SettingsError` |
| FastAPI | `/websites/fastapi_tiangolo` | `APIKeyHeader(auto_error=False)`; custom exception handlers; changing the status code through a `Response` parameter |

The psycopg error for a lock that is not available was read from the installed package:
`psycopg.errors.LockNotAvailable`, SQLSTATE `55P03`, a subclass of `OperationalError`.

## Decisions

### 1. PostgreSQL enforces "only approved loans are paid"

- **Decision**: `decisions` has a unique key on `(application_id, decision, officer_id)`.
  `disbursements` has a foreign key `(application_id, decision, approved_by)` to it, a check that
  `decision = 'approved'`, and a check that `officer_id <> approved_by`. Its primary key is
  `application_id`.
- **Rationale**: FR-003 asks for the rule on every path into the system. With these constraints a
  script or a bug that skips the API still cannot store a payout that is unapproved, self-approved, or
  a duplicate (constitution II). They are plain declarative constraints, so they are visible in one
  place and easy to explain.
- **Alternatives considered**: checks in Python only (a second code path could skip them); a trigger
  (works, but hides the rule in procedural SQL).

### 2. The idempotency key is a unique column of the disbursement

- **Decision**: `disbursements.idempotency_key` is unique across all applications. There is no separate
  idempotency table.
- **Rationale**: one key makes at most one disbursement, and the stored disbursement is the original
  result, so a replay reads that row back. A key from a refused request is not used up, because
  nothing happened with it.
- **Alternatives considered**: a table with a stored response body (useful for many endpoints; here
  there is one); Redis (the key must live as long as the loan, and it must be written in the same
  transaction as the payout).

### 3. Row lock, waiting for decisions and not waiting for disbursements

- **Decision**: both actions lock the application row. A decision waits for the lock. A disbursement
  uses `FOR UPDATE NOWAIT`, and a lock that is taken becomes `409 request_in_progress`.
- **Rationale**: for two decisions at the same moment, the second waits a few milliseconds, sees the new
  status, and is refused with the right message. For a repeated disbursement the spec wants an "in
  progress, repeat later" answer while the first is still being processed, and `NOWAIT` gives exactly
  that. The unique constraints stay as the last line of defence.
- **Alternatives considered**: relying only on constraint errors (correct, but the messages would be
  guesses); `SERIALIZABLE` isolation (needs retry code everywhere).

### 4. Refresh the row when locking it

- **Decision**: loading an application with a lock also uses `populate_existing=True`.
- **Rationale**: a SQLAlchemy session returns the object it already holds and ignores newer column
  values. After waiting for a lock, that would be the old status.

### 5. The transition table is a dictionary

- **Decision**: `app/domain/status.py` holds two maps: the changes the system may make, and the actions
  an officer may take. A change is checked together with its actor, so neither the system nor the AI
  agent can approve, reject, or disburse (FR-014). `change_status()` is the only function that changes
  `applications.status` after submission.
- **Rationale**: six statuses and six transitions fit on one screen and can be tested exhaustively.
- **Alternatives considered**: a state-machine library (another dependency to explain for six rows).

### 6. The final check is an evaluation with an identity result

- **Decision**: `evaluations.identity_result` is empty for ordinary evaluations and set
  (`match`, `mismatch`, or `not_confirmed`) on the one final check of an application. A partial unique
  index allows at most one per application. Feature 003 sets it through `evaluate_application()`.
- **Rationale**: feature 003 defines the final check as the policy evaluation after the AI submits,
  together with the identity result. One nullable column says both things and avoids a circular foreign
  key between `applications` and `evaluations`. When it is missing, approval needs a note, as the
  spec's assumption says.
- **Alternatives considered**: `applications.final_evaluation_id` (circular foreign key).

### 7. Officer identity with two headers

- **Decision**: `X-Officer-Id` and `X-Officer-Key`. `OFFICER_KEYS` is a JSON object from officer
  identity to key. Keys have at least 16 characters and differ between officers; otherwise the
  settings are refused at start-up, without printing any key. Keys are compared with `hmac.compare_digest`. Every failure gives the same
  `401 officer_not_recognized`.
- **Rationale**: the spec excludes a login system. One answer for every failure reveals nothing about
  which officers exist. Two officers with the same key would defeat the four-eyes rule, so that
  configuration is refused. With no keys configured, every officer request is refused.
- **Alternatives considered**: HTTP Basic (browsers cache it and show their own dialog, which would
  get in the way of feature 006); JWT (needs issuing and expiry for no gain here).

### 8. The approver is refused before a replay is considered

- **Decision**: a disbursement request from the approving officer is refused even when its key matches
  the stored disbursement.
- **Rationale**: SC-007 asks for 100% of these requests to be refused, and a replay should not be a way
  around it.
