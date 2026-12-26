# HTTP API: Officer Actions

Errors use the shared body of feature 001: `{"errors": [{"field", "code", "message"}]}`.

## Officer identity

Officer endpoints need two headers:

| Header | Value |
|---|---|
| `X-Officer-Id` | a known officer identity |
| `X-Officer-Key` | that officer's own key |

A missing header, an unknown officer, and a key that belongs to someone else all give the same
`401 officer_not_recognized`. The identity is checked before the body, the headers, and the existence of the
application, so the answer reveals nothing else.

## POST /applications/{id}/decision

```json
{"decision": "approve", "note": "Dokumen lengkap"}
```

`decision` is `approve` or `reject`. `note` is optional, at most 500 characters. A note that holds only
spaces counts as no note. Unknown fields are refused.

`200 OK`:

```json
{
  "application_id": "3f2b8c1e-6a4d-4f0e-9b7a-2c5d8e1f0a93",
  "status": "approved",
  "decision": {
    "decision": "approved",
    "officer_id": "officer-a",
    "decided_at": "2026-12-26T03:00:00Z",
    "note": "Dokumen lengkap",
    "policy_exception": false
  }
}
```

| Status | Code | When |
|---|---|---|
| 401 | `officer_not_recognized` | see above |
| 404 | `not_found` | unknown application |
| 409 | `invalid_transition` | the application is not in `pending_approval` |
| 422 | `note_required` | approving when the final check did not pass or does not exist, without a note |
| 422 | field errors | invalid body |

## POST /applications/{id}/disbursement

Header `Idempotency-Key`: 1 to 100 characters. No body.

`201 Created` for a new disbursement, `200 OK` with the same body when the same key is repeated for the
same application:

```json
{
  "application_id": "3f2b8c1e-6a4d-4f0e-9b7a-2c5d8e1f0a93",
  "status": "disbursed",
  "disbursement": {
    "reference": "DSB-0f8e6d1c2b3a49587766554433221100",
    "amount": 20000000,
    "officer_id": "officer-b",
    "approved_by": "officer-a",
    "idempotency_key": "K1",
    "disbursed_at": "2026-12-26T03:05:00Z"
  }
}
```

| Status | Code | When |
|---|---|---|
| 401 | `officer_not_recognized` | see above |
| 403 | `different_officer_required` | the requester approved this application, also for a repeated key |
| 404 | `not_found` | unknown application |
| 409 | `already_disbursed` | the loan is disbursed and the key is a different one |
| 409 | `invalid_transition` | any other status than `approved` |
| 409 | `idempotency_key_reused` | the key belongs to another application |
| 409 | `request_in_progress` | another request for this application is being processed; repeat it later |
| 422 | field error on `idempotency-key` | missing, empty, or too long |

## Refusal message

`invalid_transition` and `already_disbursed` name the current status and the allowed actions, for example:

- `The application is rejected. No action is allowed.`
- `The application is already disbursed. No action is allowed.`
- `The application is pending_approval. Allowed actions: approve, reject.`
- `The application is in_review. No officer action is allowed until the review ends.`

A refused disbursement of an application that was never approved adds
`Only approved applications can be disbursed.`

## GET /applications/{id} (changed)

Now needs the officer headers. Three fields are added:

```json
{
  "status_history": [
    {"from_status": null, "to_status": "submitted", "changed_at": "...", "actor": "system", "officer_id": null, "note": null}
  ],
  "decision": null,
  "disbursement": null
}
```

NIKs and phone numbers in notes are masked in every response; the stored note stays as written.

`POST /applications` stays open to applicants.
