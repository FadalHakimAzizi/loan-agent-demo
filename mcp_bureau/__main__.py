"""Launch the synthetic bureau over stdio or Streamable HTTP."""

import argparse
import asyncio
import logging
import os

import uvicorn
from mcp.server import Server
from mcp.server.stdio import stdio_server

from mcp_bureau.lookup import BureauFixtureError, BureauLookup, load_profiles
from mcp_bureau.server import AUDIT_LOGGER_NAME, BureauAccessKeyError, build_http_app, build_server


async def _run_stdio(server: Server) -> None:
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    options = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger(AUDIT_LOGGER_NAME).setLevel(logging.INFO)

    try:
        server = build_server(BureauLookup(load_profiles()))
        if options.transport == "http":
            app = build_http_app(server, os.environ.get("BUREAU_ACCESS_KEY", ""))
        else:
            asyncio.run(_run_stdio(server))
            return
    except (BureauFixtureError, BureauAccessKeyError) as error:
        parser.exit(1, f"{error}\n")

    # Imported here, because the stdio server starts for every agent run and must start quickly.
    from mcp_bureau.telemetry import start_tracing

    start_tracing("mcp-bureau", os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"))
    uvicorn.run(app, host=options.host, port=options.port, access_log=False)


if __name__ == "__main__":
    main()
