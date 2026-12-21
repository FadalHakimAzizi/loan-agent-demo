# Implementation Plan: Credit Bureau over MCP

**Branch**: `feat/002-credit-bureau-mcp` | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

## Summary

Run the synthetic credit bureau as its own MCP process. It exposes identity verification, credit
reports, and active loans through the official MCP Python SDK. A lending-side client owns session
setup, discovery, deadlines, and decoding so callers never read the bureau dataset directly.

Local development uses standard input and output (stdio). Streamable HTTP uses a shared bearer
key and checks each request before it reaches MCP. Feature 007 supplies the deployment and secret
store. Feature 003 calls the client from the agent loop with applicant details bound by the
application.

## Technical Context

| Area | Decision |
|---|---|
| Language | Python 3.12, uv, type hints, Ruff, pytest |
| Dependencies | `mcp==2.3.0` for server and client, Pydantic v2 for validation, httpx2 for the HTTP client transport, and Uvicorn for local HTTP serving |
| Storage | One read-only synthetic JSON fixture file for the server and a separate catalog of expected results for tests and evals |
| Testing | Unit tests for lookup, dataset validation, totals, and masking. Process-level MCP tests for both transports, including authorization. No database or LLM key required |
| Target | Windows or Linux for local development and Linux for the separate bureau service in feature 007 |
| Performance target | At least 95% of normal requests complete within one second on a developer laptop (SC-006). Measure the reserved slow case separately |
| Scale | 30 profiles, up to 5 active loans per profile, 3 tools |
| Integration order | Develop and verify 002 from its own branch while 001 is in review. Add the MCP dependencies to the common lockfile and confirm the regular suite after the 001 packaging baseline merges |

## Constitution Check

| Principle | Application to 002 | Status |
|---|---|---|
| I. Deterministic money logic | Use `Decimal` for installment totals and JSON integers for whole rupiah at the wire boundary | Pass |
| II. Human approval | Scope covers bureau lookup. Decisions and disbursement are handled in features 003 and 004 | N/A |
| III. Untrusted input and privacy | Treat names as lookup data. Emit fixed log fields and a masked NIK, with generic failure messages | Pass |
| IV. Synthetic data and no secrets | Use unique fixture NIKs starting with `00`. Read the HTTP bearer key from `BUREAU_ACCESS_KEY` | Pass |
| V. Tests first | Write deterministic lookup, arithmetic, protocol, and access tests before or alongside implementation | Pass |
| VI. Evidence-backed claims | Record actual catalog coverage, failure cases, and timing measurements before publishing them | Pass |
| VII. Verified dependencies | Confirm SDK APIs through Context7 and the installed 2.3.0 package. Record exact source links in [research.md](research.md) | Pass |
| VIII. Visible core skills | Build the bureau and the lending-side MCP adapter in this repository | Pass |
| IX. Simple and explainable | Load static files once and use the SDK for protocol and transports | Pass |

The design review preserves those gates. Authorization happens at the HTTP boundary, fixture
money stays exact, and the client receives data through MCP only.

## Project Structure

```text
specs/002-credit-bureau-mcp/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/
│   ├── mcp-tools.md
│   └── transports.md
└── quickstart.md

mcp_bureau/
├── __init__.py
├── __main__.py
├── models.py
├── lookup.py
├── server.py
├── profiles.json
└── catalog.json

app/agent/
└── bureau_client.py

tests/
├── unit/
│   └── test_bureau_lookup.py
└── integration/
    ├── test_bureau_stdio.py
    └── test_bureau_http.py
```

The server loads `profiles.json` at startup. The catalog is for independent expected results and
later evaluation cases. The server code and fixture paths stay on the bureau side. The adapter
uses the three MCP contracts and returns typed lookup data to callers.

## Validation and integration

- Check every catalog case over MCP. Verify the minimum category counts, expected results, and
  rejected identity mismatches. Allow a longer deadline for the slow catalog case so the test can
  check the expected result of each tool. Measure SC-006 across a mix of non-slow successes and
  negative cases.
- Run at least 100 nonmatching or malformed calls and confirm recovery using a subsequent valid
  lookup. Verify one safe audit event per call that reaches a bureau tool handler on either
  transport and one per HTTP authorization refusal. Check masking, null NIKs, and the absence of
  lookup audit events for discovery.
- Test HTTP authentication on discovery and calls. Exercise the reserved outage and timeout
  profiles. Verify the lending client's default deadline independently of the catalog. Confirm
  the slow profile does not block other requests.
- Verify SC-003 in 002 by discovering the three tools and completing the three lookups through
  the lending-side MCP client on both transports. Test its handling of malformed responses,
  authorization refusals, and transport failures. Run the same scenario through the
  recommendation agent in 003 after both 001 and 002 are available. 003 owns Groq tool
  translation and supplies NIK and name from the stored application.

## Complexity Tracking

No constitution exceptions. HTTP authorization, the simulated delay, and the separate process
follow the existing feature requirements.
