# Contract: Bureau transports and authorization

## Local stdio

Start the bureau as `python -m mcp_bureau`. MCP uses stdin and stdout. Logs go to stderr.
The lending-side client starts the process, initializes an MCP session, discovers tools,
and closes the process when it closes the session.

## Streamable HTTP

The bureau serves one stateless Streamable HTTP endpoint at `/mcp`. Configure HTTP mode with
`python -m mcp_bureau --transport http --host 127.0.0.1 --port 8001` for local verification.
Set `BUREAU_ACCESS_KEY` in the server's environment. The client sends it as
`Authorization: Bearer <key>`. Public deployment and secret storage are handled in feature 007.

Check the key for every HTTP request before the SDK handles it. A missing or wrong key returns
HTTP 401 with `{"result":"unauthorized","message":"A valid bureau access key is required."}`.
Refusals log a single event with capability `http` and an absent NIK. They never inspect the body,
return credit data, or invoke a tool.

If a valid tool request reaches a handler, the handler logs one outcome. A caller deadline
returns an error on the client side. The server records the completed result or cancellation
once, using the scoped request metadata. Cancellation in a slow lookup is not converted into
a successful outcome.

## Lending-side client

Open either SDK transport through an async context manager. Discover the same named tools
over both transports. Decode `structured_content` against the documented result contract.
Distinguish a normal result such as `not_found` from a transport failure, authorization error,
deadline, or invalid response. Apply a 10-second deadline per tool call for lending callers.
No transport failure can become a successful lookup.
