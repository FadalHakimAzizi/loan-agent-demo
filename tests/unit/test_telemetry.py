"""What leaves the service for the tracing view (specs/007, FR-010 and FR-011)."""

from uuid import UUID

import google.auth
import pytest
from google.auth.transport.requests import AuthorizedSession
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from evals.pii_scan import scan_text
from mcp_bureau.telemetry import MaskingExporter, build_provider, start_tracing
from tests.spans import tracing_view

NIK = "0012345678901234"


@pytest.fixture
def exported() -> tuple[TracerProvider, InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(MaskingExporter(exporter)))
    return provider, exporter


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        (NIK, "************1234"),
        ("nik=0012345678901234, ok", "nik=************1234, ok"),
        ("0012 3456 7890 1234", "***************1234"),
        ("telepon +62 812-3456-7890", "telepon +************7890"),
        ("081234567", "*****4567"),
        ("12345678 tokens", "12345678 tokens"),
        ("execute_tool verify_identity", "execute_tool verify_identity"),
    ],
)
def test_long_numbers_are_masked_in_every_text(
    exported: tuple[TracerProvider, InMemorySpanExporter], text: str, masked: str
) -> None:
    provider, exporter = exported
    with provider.get_tracer("test").start_as_current_span(text) as span:
        span.set_attribute("text", text)
        span.set_status(StatusCode.ERROR, text)
    [sent] = exporter.get_finished_spans()
    assert (sent.name, sent.attributes["text"], sent.status.description) == (masked,) * 3
    assert not scan_text("span", sent.to_json())


def test_an_identifier_of_an_application_is_never_mistaken_for_a_number(
    exported: tuple[TracerProvider, InMemorySpanExporter],
) -> None:
    provider, exporter = exported
    identifier = str(UUID(int=0x12345678_1234_4234_8234_123456789012))
    with provider.get_tracer("test").start_as_current_span("run") as span:
        span.set_attribute("loan.application_id", identifier)
        span.set_attribute("count", 1234567890123456)
    [sent] = exporter.get_finished_spans()
    assert sent.attributes == {"loan.application_id": identifier, "count": 1234567890123456}


def test_exceptions_leave_only_a_masked_status(
    exported: tuple[TracerProvider, InMemorySpanExporter],
) -> None:
    provider, exporter = exported
    with (
        pytest.raises(ValueError),
        provider.get_tracer("test").start_as_current_span("call"),
    ):
        raise ValueError(f"no file for {NIK}")
    [sent] = exporter.get_finished_spans()
    assert sent.events == ()
    assert sent.status.status_code is StatusCode.ERROR
    assert sent.status.description == "ValueError: no file for ************1234"


def test_everything_else_of_a_span_stays(
    exported: tuple[TracerProvider, InMemorySpanExporter],
) -> None:
    provider, exporter = exported
    tracer = provider.get_tracer("scope")
    with tracer.start_as_current_span("parent") as parent:
        link = trace.Link(parent.get_span_context())
        with tracer.start_as_current_span("child", kind=trace.SpanKind.CLIENT, links=[link]):
            pass
    child, _ = exporter.get_finished_spans()
    assert child.parent.span_id == parent.get_span_context().span_id
    assert child.context.trace_id == parent.get_span_context().trace_id
    assert child.kind is trace.SpanKind.CLIENT
    assert child.links[0].context == parent.get_span_context()
    assert child.end_time >= child.start_time > 0
    assert child.instrumentation_scope.name == "scope"
    assert child.status.status_code is StatusCode.UNSET


@pytest.mark.parametrize("ending", ["", "/"])
def test_spans_reach_the_tracing_view_with_the_name_of_the_service(ending: str) -> None:
    with tracing_view() as view:
        provider = build_provider("loan-agent", view.address + ending)
        with provider.get_tracer("test").start_as_current_span(f"nik {NIK}"):
            pass
        provider.shutdown()
        [(path, headers, _)] = view.requests
        [span] = view.spans()["loan-agent"]
    assert path == "/v1/traces"
    assert "Authorization" not in headers
    assert span.name == "nik ************1234"


def test_a_tracing_view_that_is_away_does_not_matter() -> None:
    provider = build_provider("loan-agent", "http://127.0.0.1:1")
    with provider.get_tracer("test").start_as_current_span("step"):
        pass  # Sending happens in the background, so nothing fails here.


def test_google_cloud_gets_the_token_of_the_service_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from mcp_bureau import telemetry

    asked: list[list[str]] = []

    def default(scopes: list[str]):
        asked.append(scopes)
        return google.auth.credentials.AnonymousCredentials(), "project"

    monkeypatch.setattr(google.auth, "default", default)
    assert isinstance(telemetry._session("https://telemetry.googleapis.com"), AuthorizedSession)
    assert asked == [["https://www.googleapis.com/auth/cloud-platform"]]
    assert telemetry._session("http://telemetry.googleapis.com.example.test") is None
    assert telemetry._session("http://jaeger:4318") is None


@pytest.mark.parametrize("endpoint", [None, ""])
def test_without_an_address_nothing_starts(
    monkeypatch: pytest.MonkeyPatch, endpoint: str | None
) -> None:
    def fail(_: object) -> None:
        pytest.fail("Tracing was started without an address.")

    monkeypatch.setattr(trace, "set_tracer_provider", fail)
    start_tracing("loan-agent", endpoint)
