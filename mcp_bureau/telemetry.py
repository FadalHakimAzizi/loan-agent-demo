"""Send the spans of a service to a tracing view with OTLP (spec 007, FR-010 and FR-011).

Both services use this module. The spans themselves come from app/agent/spans.py and from the MCP
SDK, which also passes the trace on from the client to the server.
"""

import re
from collections.abc import Sequence
from urllib.parse import urlsplit
from uuid import UUID

import google.auth
from google.auth.transport.requests import AuthorizedSession
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Status

# NIKs have 16 digits and phone numbers 9 to 13, with single spaces or dashes at most.
_LONG_NUMBER = re.compile(r"\d(?:[ -]?\d){8,}")
_GOOGLE_CLOUD = "telemetry.googleapis.com"


class MaskingExporter(SpanExporter):
    """The last step before spans leave the service: mask every text and drop recorded exceptions.

    Our own spans hold no applicant data. The MCP SDK records exceptions, though, and nobody
    controls what their texts contain. The status of the span still says what went wrong.
    """

    def __init__(self, exporter: SpanExporter) -> None:
        self._exporter = exporter

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return self._exporter.export([_masked(span) for span in spans])

    def shutdown(self) -> None:
        self._exporter.shutdown()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return self._exporter.force_flush(timeout_millis)


def _masked(span: ReadableSpan) -> ReadableSpan:
    description = span.status.description
    return ReadableSpan(
        name=_mask(span.name),
        context=span.context,
        parent=span.parent,
        resource=span.resource,
        attributes={key: _mask(value) for key, value in (span.attributes or {}).items()},
        links=span.links,
        kind=span.kind,
        status=Status(span.status.status_code, _mask(description) if description else None),
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )


def _mask[T](value: T) -> T | str:
    if not isinstance(value, str) or _is_uuid(value):
        return value
    return _LONG_NUMBER.sub(lambda number: "*" * (len(number[0]) - 4) + number[0][-4:], value)


def _is_uuid(text: str) -> bool:
    """An identifier such as an application's can hold many digits in a row by chance."""
    try:
        return str(UUID(text)) == text
    except ValueError:
        return False


def start_tracing(service_name: str, endpoint: str | None) -> None:
    """Call it once at start. Without an endpoint, spans cost almost nothing and go nowhere."""
    if endpoint:
        trace.set_tracer_provider(build_provider(service_name, endpoint))


def build_provider(service_name: str, endpoint: str) -> TracerProvider:
    exporter = OTLPSpanExporter(
        endpoint=f"{endpoint.rstrip('/')}/v1/traces", session=_session(endpoint)
    )
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    # In the background: a tracing view that is away never slows down or stops an agent run.
    provider.add_span_processor(BatchSpanProcessor(MaskingExporter(exporter)))
    return provider


def _session(endpoint: str) -> AuthorizedSession | None:
    """Google Cloud accepts spans only with a token of the service account."""
    if urlsplit(endpoint).hostname != _GOOGLE_CLOUD:
        return None
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    return AuthorizedSession(credentials)
