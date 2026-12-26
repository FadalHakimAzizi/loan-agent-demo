# Quickstart: Verify the credit bureau

Use Python 3.12 and uv to verify the bureau implementation. The bureau tests use synthetic
profiles and run without LLM credentials or a database.

## Standalone development

Before the shared packaging baseline from 001 lands, run bureau tests from the repository root.

```powershell
uv run --no-project --python 3.12 --with "mcp==2.3.0" --with "pydantic==2.14.4" --with "httpx2==2.16.2" --with "uvicorn==0.55.0" --with "pytest==9.2.0" python -m pytest -rP --show-capture=stdout tests/unit/test_bureau_lookup.py tests/integration/test_bureau_stdio.py tests/integration/test_bureau_http.py
```

## Shared quality gates

After the shared runtime dependencies are locked, configure the test database using the
[feature 001 quickstart](../001-loan-intake-policy/quickstart.md). From the repository root, run:

```powershell
uv sync --locked
uv run ruff check
uv run ruff format --check
uv run pytest
```

### Compatibility rehearsal with the feature 001 draft

On Windows, a temporary checkout combined feature 001 at `4e665ac` and feature 002 at
`a0a7fef`. With Python 3.12.16 and a temporary PostgreSQL 17 instance, the API suite ran
separately and reported `65 passed in 4.74s`. A subsequent single pytest run of the combined
checkout reported `294 passed in 47.08s` with the bureau dependencies supplied through
`uv run --locked --with`.

The separate candidate lockfile check collected 294 tests and ran the 229 unit and MCP tests.
The 65 PostgreSQL-backed API tests were exercised in the temporary checkout above. The final
shared quality gates use the baseline merged into `main`.

## Verify the process boundary

1. Run the stdio integration test. It starts the bureau, discovers exactly three tools, and
   checks the replies against the catalog. The process writes no log lines to protocol stdout.
2. Run the HTTP integration test. It starts a server on loopback with a temporary key, rejects
   missing and incorrect keys before discovery or dispatch, and repeats valid lookups with that
   key. See the [transport contract](contracts/transports.md) for the HTTP command and
   environment variable.
3. Use the reserved outage and slow cases. Check the slow profile's expected result for all
   three tools with a deadline above 11 seconds. In a separate test, verify the adapter reports
   a timeout at its default 10-second deadline and a normal lookup completes while the slow one
   is running.
4. Run the negative request and log scan cases. Confirm at least 100 negative calls return
   clear results and a subsequent valid lookup works. Verify audit event counts and masking on
   both transports. Use the actual test output to confirm at least 95% of the measured non-slow
   calls, covering successful and negative results, return within one second.
5. Verify the adapter discovers and calls the three tools on both transports using an example
   from the catalog. Verify it reports malformed replies, authorization refusals, and transport
   failures. Feature 003 repeats the successful calls through the recommendation agent for SC-003.
