# Implementation Plan: Officer Console

**Branch**: `feat/006-officer-console` | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/006-officer-console/spec.md`

## Summary

Server-rendered pages in the existing FastAPI app: an applicant form with ready-made demo applicants, a
status page for applicants, and a console for officers with a list, a detail page, and the actions of
feature 004. Jinja2 renders every page. HTMX (one local file) sends the actions, refreshes a page while the
AI reviews, and swaps the detail section. The pages call the same Python functions as the JSON API, so
the console has no rules of its own.

## Technical Context

**Language/Version**: Python 3.12, managed with uv

**Primary Dependencies**: Jinja2 3.1 (already installed with FastAPI), HTMX 2.0.11 as a file in the
repository, and `itsdangerous` 2 (new) to sign the session cookie.

**Storage**: no new tables. One new query for the list.

**Testing**: pytest with FastAPI's `TestClient` for every page and action; a check in a real browser at
1366 x 768 for layout, keyboard, polling, and double clicks.

**Target Platform**: current desktop browsers

**Project Type**: Web service with server-rendered pages

**Performance Goals**: every message within 2 seconds in the demo (SC-002)

**Constraints**: no frontend build step; no script or style from another host; all texts in Indonesian;
no unmasked NIK or phone number in any page

**Scale/Scope**: 6 pages, 2 officer actions, demo traffic

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | How this plan complies | Status |
|---|---|---|
| I. Deterministic money logic | Pages show stored values and calculate nothing. | Pass |
| II. Human approval before money moves | Actions go through `decide_application()` and `disburse_application()`. The disburse form carries one idempotency key per page. | Pass |
| III. Untrusted input and privacy | Templates escape everything and get the masked data of the JSON API. A strict Content-Security-Policy allows no inline script. | Pass |
| IV. Synthetic data and no secrets | Demo applicants are profiles of the synthetic bureau. The session secret comes from the environment. The cookie never holds the officer's key. | Pass |
| V. Tests first for deterministic logic | Display functions, session, every page, and every refusal have tests. | Pass |
| VI. Evidence-backed claims | SC-001 needs three people and stays open until they have tried it. | Pass |
| VII. Verified dependencies | HTMX, FastAPI templates and forms checked with Context7; see [research.md](research.md). | Pass |
| VIII. Visible core skills | The trace page makes the agent loop and the MCP calls visible. | Pass |
| IX. Simple and explainable | No JavaScript framework, no build step, one stylesheet, one short script. | Pass |

**Result**: all gates pass. No violations to justify.

**Re-check after Phase 1 design**: still passing.

## Project Structure

### Documentation (this feature)

```text
specs/006-officer-console/
├── plan.md  research.md  data-model.md  quickstart.md  tasks.md
├── contracts/pages.md      # addresses, access, and messages
└── checklists/
```

### Source Code (repository root)

```text
app/
├── main.py                 # + the pages, static files
├── settings.py             # + SESSION_SECRET
├── officer_actions.py      # the policy exception test is public, so the console can warn
├── db/repository.py        # + list of applications
└── web/
    ├── pages.py            # new: render a page with its security headers; the error pages
    ├── display.py          # new: Indonesian labels, amounts, times, rule values
    ├── sessions.py         # new: signed cookie, sign-in check, form token
    ├── messages.py         # new: Indonesian text for refusals and field errors
    ├── demo_applicants.py  # new: one applicant per bureau category
    ├── applicant.py        # new: form, confirmation, status page
    ├── console.py          # new: sign-in, list, detail, actions
    ├── templates/*.html
    └── static/             # app.css, console.js, htmx-2.0.11.min.js
tests/web/                  # new
```

**Structure Decision**: the console calls the service functions directly and not the JSON API over HTTP.
It uses `ApplicationOut`, the output model of the API, as its view of an application, because that model
already masks everything.

## Complexity Tracking

No constitution violations; nothing to justify.
