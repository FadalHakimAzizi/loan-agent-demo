# Data Model: Officer Console

No table changes.

## Console session (signed cookie `konsol`)

| Field | Meaning |
|---|---|
| `officer` | officer identity |
| `tag` | HMAC of the officer's key with the session secret |
| `token` | random value that every console form must send back |

## List row

`id`, short identifier (first 8 characters), masked name, amount, tenor, status, final recommendation or
none, submission time. Sorted by submission time, newest first, then by `id`. 20 per page.

## Detail page

`ApplicationOut` of the JSON API (all identifiers masked), plus:

- the identity result of the final check, because it explains a policy exception;
- the actions that the current status allows, from `OFFICER_ACTIONS` (feature 004);
- whether approving would be a policy exception, from the same function that feature 004 uses;
- one new idempotency key when the application is approved and the officer is not the approver.

## Applicant status view

Reference, submission time, amount, tenor, and a status text. The template gets only these values.

## Demo applicant

Key, label, and the fields of the form. NIK and name are those of a bureau profile (feature 002).

## Setting

| Variable | Default | Meaning |
|---|---|---|
| `SESSION_SECRET` | random at every start | signs the session cookie; at least 32 characters |
