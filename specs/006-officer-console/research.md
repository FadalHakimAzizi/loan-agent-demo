# Research: Officer Console

Checked on 2026-12-26 with Context7 (`/bigskysoftware/htmx` v2.0.11, `/websites/fastapi_tiangolo`) and
the npm registry (`latest` is 2.0.11; version 4 is published as `next`).

## 1. HTMX without partial templates

- **Decision**: every route renders the whole page. HTMX takes the part it needs with
  `hx-select="#detail"` and replaces it with `hx-swap="outerHTML"`.
- **Rationale**: one template per page and one code path for a normal request and an HTMX request.
- **Alternative considered**: separate partial templates. Faster, but every page would exist twice.

## 2. Errors must show the current status

- **Decision**: a refused action answers with its real status code (403, 409, 422) and the whole detail
  page with an error message. The HTMX setting `responseHandling` swaps 4xx answers too. For 5xx,
  time-outs, and lost connections a short script shows a message and leaves the page as it is.
- **Rationale**: after a lost connection the page still holds the same idempotency key, so pressing
  "Cairkan" again repeats the same request (FR-007).
- When a disbursement is refused and the loan is still approved, the new page keeps the key it was sent.

## 3. Session

- **Decision**: a signed cookie (`itsdangerous`) with the officer's identity, a random form token, and a
  tag computed from the officer's key and the session secret. HttpOnly, SameSite=Lax, only for `/konsol`,
  `Secure` over HTTPS, and without an expiry date, so it ends with the browser.
- The key itself is not in the cookie, because a signed cookie can be read. The tag makes a session
  invalid when the officer's key changes.
- Every form holds the form token, and a request without it is refused, so another site cannot act for
  a signed-in officer.
- `SESSION_SECRET` is optional. Without it the app makes a random one at start, and a restart signs
  everybody out. Several instances need a shared one.
- **Alternatives considered**: Starlette's `SessionMiddleware` reads its settings when the app object is
  created and covers every address, also the JSON API. A session table would allow sign-out from the
  server, which this demo does not need.

## 4. Applicant text stays text

- **Decision**: Jinja2 escapes every value, no template uses `|safe`, and the pages send a
  Content-Security-Policy that allows scripts and styles only from this app and no inline code. HTMX runs
  with `allowEval`, `allowScriptTags`, and `includeIndicatorStyles` off.
- **Rationale**: if an escape were ever missing, the browser would still refuse to run the script.

## 5. Refreshing during a review

- **Decision**: while the status is `submitted` or `in_review`, the detail section asks for itself every
  5 seconds. The answer after the review has no trigger, so the refreshing ends by itself.
- **Alternative considered**: server-sent events. The spec excludes instant updates.

## 6. Demo applicants

- **Decision**: a list in code with one applicant for each of the 8 bureau categories. A link fills the
  form through the server (`/ajukan?contoh=...`), so it works without a script.
- A test compares every NIK and name with the bureau catalog.
