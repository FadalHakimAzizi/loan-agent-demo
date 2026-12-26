"""One agent run is one trace, across our loop, the MCP client, and the bureau (specs/007, US3)."""

import json
from collections.abc import Iterator

import pytest
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from app.agent.ai_client import AiCallFailed, AiReply, InvalidToolCall, TokenUsage
from app.agent.worker import review_next_application
from evals.pii_scan import scan_text
from tests.agent.conftest import APPLICANT, Harness
from tests.agent.fakes import (
    CHECK_USAGE,
    UNAVAILABLE,
    FakeBureau,
    ScriptedAi,
    call,
    gather_facts,
    never_answers,
    submit,
)
from tests.spans import collected_spans, tree

CHAT = "chat openai/gpt-oss-120b"
CHECK = "chat openai/gpt-oss-20b"


@pytest.fixture
def spans() -> Iterator[InMemorySpanExporter]:
    with collected_spans() as exporter:
        yield exporter


def named(spans: InMemorySpanExporter, name: str) -> ReadableSpan:
    [found] = [span for span in spans.get_finished_spans() if span.name == name]
    return found


def bureau_call(name: str) -> list[str]:
    """The tool and the bureau's own span. Over HTTP, a client span of the MCP SDK is in between."""
    return [f"    execute_tool {name}", f"      tools/call {name}"]


def test_a_run_is_one_connected_trace_with_every_step(
    agent: Harness, spans: InMemorySpanExporter
) -> None:
    application = agent.review(ScriptedAi(*gather_facts(), submit("approve")))
    finished = spans.get_finished_spans()
    assert len({span.context.trace_id for span in finished}) == 1
    assert tree(finished) == [
        "agent_run",
        f"  {CHECK}",
        "  attempt 1",
        "    server/discover",
        "    tools/list",
        f"    {CHAT}",
        *bureau_call("verify_identity"),
        f"    {CHAT}",
        *bureau_call("get_credit_report"),
        f"    {CHAT}",
        *bureau_call("list_active_loans"),
        f"    {CHAT}",
        "    execute_tool calculate_installment",
        f"    {CHAT}",
        "    execute_tool evaluate_policy",
        f"    {CHAT}",
        "    execute_tool submit_recommendation",
        "  final_check",
    ]
    root = named(spans, "agent_run")
    assert root.attributes == {
        "loan.application_id": str(application.id),
        "loan.run_id": str(application.agent_run.id),
        "loan.outcome": "submitted",
    }
    assert all(span.end_time >= span.start_time for span in finished)
    assert all(span.status.status_code is not StatusCode.ERROR for span in finished)


def test_every_ai_call_shows_its_model_and_tokens(
    agent: Harness, spans: InMemorySpanExporter
) -> None:
    application = agent.review(ScriptedAi(*gather_facts(), submit("approve")))
    chats = [span for span in spans.get_finished_spans() if span.name.startswith("chat")]
    steps = [step for step in application.agent_run.steps if step.kind != "tool_call"]
    assert len(chats) == len(steps) == 7
    for span, step in zip(chats, steps, strict=True):
        assert span.attributes == {
            "gen_ai.operation.name": "chat",
            "gen_ai.request.model": step.name,
            "gen_ai.usage.input_tokens": step.input_tokens,
            "gen_ai.usage.cache_read.input_tokens": step.cached_input_tokens,
            "gen_ai.usage.output_tokens": step.output_tokens,
            "loan.result": step.result,
        }
    assert chats[0].attributes["gen_ai.usage.input_tokens"] == CHECK_USAGE.input


def test_no_applicant_data_is_in_a_span(agent: Harness, spans: InMemorySpanExporter) -> None:
    purpose = "Modal usaha, hubungi 081234567890 atau NIK 0098765432109876"
    agent.review(
        ScriptedAi(call("verify_identity", '{"nik": "0012345678901234"}'), submit("approve")),
        application={"purpose": purpose},
    )
    sent = json.dumps([json.loads(span.to_json()) for span in spans.get_finished_spans()])
    assert not scan_text("spans", sent)
    for text in (APPLICANT.full_name, "Modal usaha", "081234567890", APPLICANT.nik):
        assert text not in sent


@pytest.mark.parametrize(
    ("answer", "result"),
    [
        (InvalidToolCall("{broken"), "invalid_tool_call"),
        (AiReply(finish_reason="length", usage=TokenUsage(5, 0, 5)), "cut_off"),
    ],
)
def test_an_ai_call_that_failed_is_marked(
    agent: Harness, spans: InMemorySpanExporter, answer: object, result: str
) -> None:
    agent.review(ScriptedAi(answer, submit("refer_to_human")))
    failed = [s for s in spans.get_finished_spans() if s.status.status_code is StatusCode.ERROR]
    assert [(span.name, span.status.description) for span in failed] == [(CHAT, result)]


def test_a_failed_tool_is_marked_and_the_run_is_not(
    agent: Harness, spans: InMemorySpanExporter
) -> None:
    agent.review(
        ScriptedAi(call("get_credit_report"), call("no_such_tool"), submit("refer_to_human")),
        FakeBureau(credit=UNAVAILABLE),
    )
    tool = named(spans, "execute_tool get_credit_report")
    assert tool.status.description == "temporarily_unavailable"
    assert tool.attributes["gen_ai.tool.name"] == "get_credit_report"
    assert named(spans, "execute_tool no_such_tool").status.status_code is StatusCode.ERROR
    assert named(spans, "agent_run").status.status_code is StatusCode.UNSET


def test_a_refused_submission_is_marked(agent: Harness, spans: InMemorySpanExporter) -> None:
    agent.review(ScriptedAi(call("submit_recommendation", "{}"), submit("refer_to_human")))
    results = [
        (span.attributes["loan.result"], span.status.status_code)
        for span in spans.get_finished_spans()
        if span.name == "execute_tool submit_recommendation"
    ]
    assert results == [("invalid_submission", StatusCode.ERROR), ("accepted", StatusCode.UNSET)]


def test_a_referral_after_two_failed_attempts_shows_where_it_failed(
    agent: Harness, spans: InMemorySpanExporter
) -> None:
    refused = AiCallFailed("service_error", "status 500")
    agent.review(ScriptedAi(refused, refused, injection=refused))
    for name in ("attempt 1", "attempt 2", "agent_run"):
        span = named(spans, name)
        assert (span.attributes["loan.outcome"], span.status.description) == (
            ("service_error", "service_error")
        )
    assert named(spans, "attempt 2").attributes["loan.attempt"] == 2
    assert named(spans, CHECK).status.description == "not_checked"
    assert "status 500" not in "".join(span.to_json() for span in spans.get_finished_spans())


def test_a_step_that_the_time_limit_cancels_is_marked(
    agent: Harness, spans: InMemorySpanExporter
) -> None:
    agent.review(ScriptedAi(never_answers, never_answers), agent_time_limit_seconds=0.3)
    chats = [span for span in spans.get_finished_spans() if span.name == CHAT]
    assert [span.status.description for span in chats] == ["time_limit", "time_limit"]
    assert named(spans, "agent_run").attributes["loan.outcome"] == "time_limit"


def test_two_runs_are_two_traces(agent: Harness, spans: InMemorySpanExporter) -> None:
    for _ in range(2):
        agent.submit()
        assert review_next_application(agent.services(ScriptedAi(submit("refer_to_human"))))
    roots = [span for span in spans.get_finished_spans() if span.name == "agent_run"]
    assert len({span.context.trace_id for span in roots}) == 2
