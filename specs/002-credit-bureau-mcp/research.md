# Research: Credit Bureau over MCP

## 1. Use the official MCP SDK v2 server and client

**Decision.** Pin `mcp==2.3.0`. Use the SDK's low-level `Server` with its `on_list_tools` and
`on_call_tool` callbacks. Describe input and output in `mcp.types.Tool` and return a
`CallToolResult` with `structured_content`. Validate the inner arguments in the callback.
Use the public `mcp.Client` for discovery and calls.

**Rationale.** The SDK handles the protocol. The callback can return a typed `invalid_request`
and log one safe event even when the tool arguments are incomplete or have the wrong type.

**Alternatives.** The higher-level `MCPServer` decorator is shorter for simple tools, but it
validates before invoking the function. Its error can include the rejected value, and the tool
cannot record its audit event. Handwritten protocol handling would duplicate SDK behavior.

Context7 resolved `/modelcontextprotocol/python-sdk`. The installed 2.3.0 package confirmed
the v2 method names and snake-case result attributes. [2.3.0 release](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.3.0) ·
[Pinned server source](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/src/mcp/server/lowlevel/server.py) ·
[Pinned client source](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/src/mcp/client/client.py)

## 2. Use stdio locally and authenticate every HTTP request

**Decision.** For stdio, use `stdio_server()` and run the SDK server on the provided streams.
For network serving, use `Server.streamable_http_app(stateless_http=True, json_response=True)`.
Wrap the HTTP application with a check for `Authorization: Bearer` and compare the configured
key in constant time before passing the request to MCP. Pass ASGI lifespan events through.
Refuse to start HTTP mode if the key is missing. Stdio uses stderr for logs and needs no key.

**Rationale.** A transport-level check covers discovery and tool calls without inspecting
applicant data on denied requests. The stateless configuration avoids keeping per-client state
for independent lookups. Feature 007 supplies the secret manager and deployment.

**Alternatives.** Tool-level checks would leave discovery and other MCP operations unauthenticated.
The SDK's OAuth flows require more infrastructure than a shared service key.

The official client accepts the stdio configuration through `StdioServerParameters`. For HTTP,
give `streamable_http_client()` an `httpx2.AsyncClient` with the bearer header. Its owner closes
the HTTP client. [Stdio backend](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/src/mcp/server/stdio.py) ·
[Pinned HTTP client source](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/src/mcp/client/streamable_http.py)

## 3. Keep request logs to fixed metadata

**Decision.** Log one event for each call that reaches a bureau tool handler and for each HTTP
authorization refusal. Record the capability or `http` boundary, the masked NIK, the result,
UTC time, and elapsed duration. Validate a NIK's format before deriving its last four digits.
For an authorization refusal or a missing or malformed identifier, use null. Keep tool argument
and request body logging disabled. Discovery and other protocol operations are outside lookup
auditing.

**Rationale.** The server can diagnose lookup behavior without exposing an applicant's name,
NIK, raw input, or authorization key.

**Alternatives.** Logging whole payloads and trying to redact them would spread the masking
requirement across more code and include data the operator does not need.

## 4. Use a static fixture and separate expectations

**Decision.** Load and validate the fixture once at startup. Use whole rupiah on disk and on
the wire, and use `Decimal` for the sum. Keep a separate expected-results catalog keyed by
scenario for tests and feature 005.

**Rationale.** Fixed reports and a separate reference catalog let us verify behavior without a
database, a scoring model, or dates that change when tests run.

**Alternatives.** Computing the catalog from the live server would let a bug change both the
actual and the expected results. A database would add setup without a runtime editing requirement.

## 5. Reserve independent development and full integration checks

**Decision.** Develop and test the bureau without modifying 001's in-progress package setup.
Use `uv run --no-project` with pinned dependencies for standalone checks. When 001 merges,
add the bureau dependencies to the shared project and lockfile and run the full suite. Set the
slow fixture delay to 11 seconds. Use an explicit 10-second per-tool-call deadline in the
lending client and a longer deadline for the test that verifies the slow fixture eventually
returns its normal result.

**Rationale.** The client and network tests can prove the bureau contract without PostgreSQL
or an LLM key. Feature 003 can then verify discovery and calls from the real agent loop.

**Alternatives.** A second project and lockfile would duplicate tooling. Waiting for the agent
loop to exercise bureau code would prevent the two prerequisite features from progressing
independently.
