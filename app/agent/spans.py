"""Spans of an agent run for the tracing view (spec 007, FR-010).

A span says what ran, how long, with which result, and with how many tokens. It never holds an
input or an output; those are in the trace of the console. Names and token attributes follow the
OpenTelemetry conventions for generative AI.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.trace import Span, StatusCode

from app.agent.trace import Step

_tracer = trace.get_tracer("loan-agent")


@contextmanager
def span(name: str, **attributes: str | int) -> Iterator[Span]:
    # Exceptions are not recorded, because their text can hold what the AI or the bureau wrote.
    with _tracer.start_as_current_span(
        name,
        attributes={f"loan.{key}": value for key, value in attributes.items()},
        record_exception=False,
        set_status_on_exception=False,
    ) as current:
        yield current


@contextmanager
def step_span(step: Step) -> Iterator[None]:
    operation = "execute_tool" if step.kind == "tool_call" else "chat"
    with span(f"{operation} {step.name[:100]}") as current:
        current.set_attribute("gen_ai.operation.name", operation)
        try:
            yield
        finally:
            current.set_attribute("loan.result", step.result)
            if step.kind == "tool_call":
                current.set_attribute("gen_ai.tool.name", step.name[:100])
            else:
                current.set_attribute("gen_ai.request.model", step.name)
                current.set_attribute("gen_ai.usage.input_tokens", step.usage.input)
                current.set_attribute(
                    "gen_ai.usage.cache_read.input_tokens", step.usage.cached_input
                )
                current.set_attribute("gen_ai.usage.output_tokens", step.usage.output)
            if step.failed:
                mark_failed(current, step.result)


def mark_failed(current: Span, problem: str) -> None:
    current.set_status(StatusCode.ERROR, problem)
