# Contract: pages

All pages are Indonesian HTML. The JSON API of features 001 to 005 does not change.

| Address | Who | What |
|---|---|---|
| `GET /` | everyone | goes to `/ajukan` |
| `GET /ajukan` | everyone | applicant form; `?contoh=<key>` fills it with a demo applicant |
| `POST /ajukan` | everyone | valid: goes to the confirmation. Invalid: 422, the form with errors next to the fields and all values kept |
| `GET /ajukan/diterima/{id}` | everyone | confirmation with the reference and the link to the status page |
| `GET /status/{id}` | everyone with the reference | reference, submission time, amount, tenor, status text |
| `GET /konsol/masuk`, `POST /konsol/masuk` | everyone | sign in; a wrong identity or key gives 401 and one message for both |
| `POST /konsol/keluar` | officer | forgets the session |
| `GET /konsol` | officer | list; `?status=` one status, `?halaman=` page number. Unknown values mean "all" and page 1 |
| `GET /konsol/pengajuan/{id}` | officer | detail page |
| `POST /konsol/pengajuan/{id}/keputusan` | officer | fields `decision` (`approve` or `reject`), `note`, `token` |
| `POST /konsol/pengajuan/{id}/pencairan` | officer | fields `idempotency_key`, `token` |

- Without a session, a console page goes to `/konsol/masuk` (303, or `HX-Redirect` for an HTMX request).
- An unknown, malformed, or guessed reference gives the same 404 page everywhere.
- A form without the right token gives 403 and changes nothing.
- An action always answers with the detail page: 200 and a success message, or the status code of
  feature 004 and an error message.

## Messages after an action

| Situation (code of feature 004) | Message says |
|---|---|
| approved, rejected | that the loan is approved or rejected |
| disbursed, also for a repeated key | the disbursement reference |
| `invalid_transition` | the status has changed, and which status it has now |
| `note_required` | approving is a policy exception and needs a note |
| `different_officer_required` | another officer must disburse |
| `already_disbursed` | the loan was disbursed before; no second payment was made |
| `request_in_progress` | another request is being processed; try again |
| `idempotency_key_reused` | open the page again |
| connection lost, time-out, server error | the result is not known; pressing again is safe |

## Security headers on every page

`Content-Security-Policy` (only this app, no inline code, no framing), `X-Content-Type-Options: nosniff`,
`Referrer-Policy: same-origin`, `Cache-Control: no-store`.
