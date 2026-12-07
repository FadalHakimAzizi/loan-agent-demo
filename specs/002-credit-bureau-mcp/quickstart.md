# Quickstart: Verify the credit bureau

Run these checks after the implementation tasks are complete. Use Python 3.12 and uv.
The test profiles are synthetic. The suite needs no LLM credentials or database.

## Standalone development

Before the shared packaging baseline from 001 lands, run bureau tests from the repository root.

```powershell
uv run --no-project --python 3.12 --with "mcp==2.3.0" --with "pydantic==2.14.4" --with "httpx2==2.16.2" --with "uvicorn==0.55.0" --with "pytest==9.2.0" python -m pytest tests/unit/test_bureau_lookup.py tests/integration/test_bureau_stdio.py tests/integration/test_bureau_http.py
```

After the shared runtime dependencies are locked, use `uv sync --locked` and `uv run pytest`
from the repository root for the full suite.

## Verify the process boundary

1. Run the stdio integration test. It starts the bureau, discovers exactly three tools, and
   checks the replies against the catalog. The process writes no log lines to protocol stdout.
2. Run the HTTP integration test. It starts a server on loopback with a temporary key, rejects
   missing and incorrect keys before discovery or dispatch, and repeats valid lookups with that
   key. See the [transport contract](contracts/transports.md) for the HTTP command and
   environment variable.
3. Use the reserved outage and slow cases. Verify the unavailable result and a real 10-second
   client deadline for the 11-second lookup. A valid normal lookup still completes while the
   delayed one is running.
4. Run the negative request and log scan cases. Confirm at least 100 negative calls return
   clear results and a subsequent valid lookup works. Check the catalog coverage and timing
   thresholds from the spec using the actual test output.
5. Verify the adapter discovers and calls the three tools without reading bureau fixtures.
   Feature 003 repeats the check through the recommendation agent for SC-003.
