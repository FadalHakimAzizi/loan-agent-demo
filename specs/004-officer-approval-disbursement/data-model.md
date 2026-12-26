# Data Model: Officer Approval and Safe Disbursement

Changes to the schema of feature 001. All are in migration `0003`. Times are stored with a time zone.

## applications (changed)

| Column | Change |
|---|---|
| status | check: one of `submitted`, `in_review`, `pending_approval`, `approved`, `rejected`, `disbursed` |

## evaluations (changed)

| Column | Type | Rules |
|---|---|---|
| identity_result | VARCHAR(20), null | null, `match`, `mismatch`, or `not_confirmed`. Set only on the final check of the application |

A partial unique index on `application_id` where `identity_result IS NOT NULL` allows one final check
per application. The final check **passed** when `identity_result = 'match'` and `outcome = 'passed'`.

## status_changes (new, append-only)

| Column | Type | Rules |
|---|---|---|
| application_id | UUID | primary key part 1, foreign key to `applications.id` |
| sequence | INTEGER | primary key part 2, starts at 1 for each application |
| from_status | VARCHAR(30), null | null only for the first entry |
| to_status | VARCHAR(30) | a known status |
| changed_at | TIMESTAMPTZ | |
| actor | VARCHAR(10) | `system`, `agent`, or `officer` |
| officer_id | VARCHAR(50), null | set exactly when `actor = 'officer'` |
| note | VARCHAR(500), null | |

The migration adds the first entry (`submitted`, by the system, at `submitted_at`) for applications that
already exist. The code has no update or delete path for this table.

## decisions (new)

| Column | Type | Rules |
|---|---|---|
| application_id | UUID | primary key, foreign key to `applications.id`: one decision per application |
| decision | VARCHAR(10) | `approved` or `rejected` |
| officer_id | VARCHAR(50) | |
| decided_at | TIMESTAMPTZ | |
| note | VARCHAR(500), null | |
| policy_exception | BOOLEAN | true only for an approval, and only with a note |

Unique: `(application_id, decision, officer_id)`, the target of the foreign key below.

## disbursements (new)

| Column | Type | Rules |
|---|---|---|
| application_id | UUID | primary key: one disbursement per application |
| decision | VARCHAR(10) | always `approved` |
| approved_by | VARCHAR(50) | |
| officer_id | VARCHAR(50) | differs from `approved_by` (four-eyes rule) |
| amount | NUMERIC(15, 0) | at least 1; the application's requested amount |
| idempotency_key | VARCHAR(100) | 1 to 100 characters, unique across all applications |
| reference | VARCHAR(40) | unique, `DSB-` and 32 hexadecimal digits |
| disbursed_at | TIMESTAMPTZ | |

Foreign key: `(application_id, decision, approved_by)` to
`decisions (application_id, decision, officer_id)`.

## Status transitions

| From | Action | To | Actor |
|---|---|---|---|
| submitted | start review | in_review | system or agent |
| submitted | refer | pending_approval | system or agent |
| in_review | finish review | pending_approval | system or agent |
| pending_approval | approve | approved | officer |
| pending_approval | reject | rejected | officer |
| approved | disburse | disbursed | officer |

`rejected` and `disbursed` are final.
