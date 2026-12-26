"""Collect spans in tests: in memory, or as a small tracing view that receives OTLP over HTTP."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from opentelemetry import trace
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from mcp_bureau.telemetry import MaskingExporter


@lru_cache
def _memory() -> InMemorySpanExporter:
    """OpenTelemetry accepts one provider per process, so all tests share this one."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(MaskingExporter(exporter)))
    trace.set_tracer_provider(provider)
    return exporter


@contextmanager
def collected_spans() -> Iterator[InMemorySpanExporter]:
    exporter = _memory()
    exporter.clear()
    yield exporter
    exporter.clear()


def tree(spans: tuple[ReadableSpan, ...]) -> list[str]:
    """The spans as an indented list, in the order in which they started."""
    children: dict[int | None, list[ReadableSpan]] = {}
    for span in sorted(spans, key=lambda span: span.start_time):
        children.setdefault(span.parent.span_id if span.parent else None, []).append(span)

    def lines(parent: int | None, depth: int) -> list[str]:
        result = []
        for span in children.get(parent, []):
            result += ["  " * depth + span.name, *lines(span.context.span_id, depth + 1)]
        return result

    return lines(None, 0)


class TracingView:
    def __init__(self, address: str) -> None:
        self.address = address
        self.requests: list[tuple[str, dict[str, str], ExportTraceServiceRequest]] = []

    def spans(self) -> dict[str, list]:
        """The received spans by service name."""
        found: dict[str, list] = {}
        for _, _, request in self.requests:
            for group in request.resource_spans:
                [service] = [
                    attribute.value.string_value
                    for attribute in group.resource.attributes
                    if attribute.key == "service.name"
                ]
                for scope in group.scope_spans:
                    found.setdefault(service, []).extend(scope.spans)
        return found


@contextmanager
def tracing_view() -> Iterator[TracingView]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            request = ExportTraceServiceRequest.FromString(body)
            view.requests.append((self.path, dict(self.headers), request))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    view = TracingView(f"http://127.0.0.1:{server.server_port}")
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield view
    finally:
        server.shutdown()
        server.server_close()
