"""One attempt of the agent: ask the AI, run the tool it calls, send the result back, repeat.

The attempt ends with the first valid submission, or with a failure. It never raises for something
that the AI, a tool, or the bureau did wrong. It knows nothing about the database or about Groq.
"""

import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from app.agent.ai_client import AiCallFailed, AiClient, AiReply, InvalidToolCall, ToolCall
from app.agent.spans import step_span
from app.agent.submission import SUBMIT_TOOL, InvalidSubmission, Submission, parse_submission
from app.agent.tools import Facts, Toolbox, ToolResult
from app.agent.trace import Step
from app.domain.recommendation import FailureCode

RecordStep = Callable[[Step], None]

CUT_OFF_NOTICE = (
    "System notice: your last answer was cut off before it finished, so it was not used. "
    "Continue with one short tool call."
)
INVALID_CALL_NOTICE = (
    "System notice: your last answer was not a valid tool call, so it was not used. "
    "Call exactly one of the tools, with arguments that match its schema."
)


@dataclass(frozen=True)
class Submitted:
    submission: Submission
    facts: Facts


@dataclass(frozen=True)
class Failed:
    code: FailureCode
    temporary: bool = False


@contextmanager
def recorded(step: Step, record: RecordStep) -> Iterator[Step]:
    """Record the step however it ends, also when the time limit cancels it."""
    try:
        with step_span(step):
            yield step
    finally:
        step.stop_clock()
        record(step)


async def run_attempt(
    ai: AiClient,
    toolbox: Toolbox,
    messages: list[dict[str, Any]],
    record: RecordStep,
    *,
    model: str,
    step_limit: int,
    deadline: float,
) -> Submitted | Failed:
    """`deadline` is the end of the attempt on the clock of the running event loop."""
    tools = toolbox.definitions()
    already_recorded = 0
    for _ in range(step_limit):
        step = Step(
            "ai_call",
            model,
            {"earlier_messages": already_recorded, "new_messages": messages[already_recorded:]},
        )
        already_recorded = len(messages)
        try:
            with recorded(step, record):
                reply = await _ask(ai, messages, tools, step)
        except InvalidToolCall:
            messages.append({"role": "user", "content": INVALID_CALL_NOTICE})
            continue
        except AiCallFailed as failure:
            time_left = deadline - asyncio.get_running_loop().time()
            if failure.retry_after is None or failure.retry_after >= time_left:
                return Failed(failure.code, temporary=failure.temporary)
            await asyncio.sleep(failure.retry_after)
            continue

        if reply.finish_reason == "length":
            messages.append({"role": "user", "content": CUT_OFF_NOTICE})
            continue
        if not reply.tool_calls:
            return Failed("no_recommendation")

        messages.append(_assistant_message(reply))
        for call in reply.tool_calls:
            result = await _run_tool(toolbox, call, record)
            if isinstance(result, Submission):
                return Submitted(result, toolbox.facts)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "name": call.name,
                    "content": result.as_message(),
                }
            )
    return Failed("step_limit")


async def _ask(ai: AiClient, messages: list[dict], tools: list[dict], step: Step) -> AiReply:
    try:
        reply = await ai.complete(messages, tools)
    except InvalidToolCall as exc:
        step.finish("invalid_tool_call", {"generated": exc.generated}, failed=True)
        raise
    except AiCallFailed as exc:
        problem = {"detail": exc.detail, "retry_after_seconds": exc.retry_after}
        step.finish(exc.code, problem, failed=True)
        raise
    cut_off = reply.finish_reason == "length"
    step.finish(
        "cut_off" if cut_off else "ok",
        {
            "finish_reason": reply.finish_reason,
            "content": reply.content,
            "tool_calls": [
                {"name": call.name, "arguments": call.arguments} for call in reply.tool_calls
            ],
        },
        reasoning=reply.reasoning,
        usage=reply.usage,
        failed=cut_off,
    )
    return reply


async def _run_tool(
    toolbox: Toolbox, call: ToolCall, record: RecordStep
) -> ToolResult | Submission:
    if call.name == SUBMIT_TOOL:
        with recorded(Step("tool_call", call.name, {"from_ai": call.arguments}), record) as step:
            try:
                submission = parse_submission(call.arguments)
            except InvalidSubmission as exc:
                result = ToolResult("invalid_submission", False, {"problems": exc.problems})
                step.finish(result.result, result.data, failed=True)
                return result
            step.finish("accepted")
            return submission

    recorded_input = toolbox.recorded_input(call.name, call.arguments)
    with recorded(Step("tool_call", call.name, recorded_input), record) as step:
        result = await toolbox.call(call.name, call.arguments)
        step.finish(result.result, result.data, failed=not result.ok)
        return result


def _assistant_message(reply: AiReply) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": reply.content,
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in reply.tool_calls
        ],
    }
