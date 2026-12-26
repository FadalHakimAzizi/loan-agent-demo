# Research: AI Recommendation Agent

Sources: Context7 (`/websites/console_groq`, `/groq/groq-python`, `/modelcontextprotocol/python-sdk`),
the installed packages `groq` 1.7.0 and `mcp` 2.4.1, and a small experiment with a local MCP server.
All checked on 2026-12-26.

## 1. Where applications wait for a run

- **Decision**: PostgreSQL. A `submitted` application without a run is waiting. A worker claims the
  oldest one in a transaction that first takes an advisory lock, counts the runs in progress, and
  stops when the limit is reached.
- **Rationale**: the application is already stored there, so accepting it and queueing it cannot
  disagree. The advisory lock makes the limit of 2 (FR-021) and the order of submission hold for all
  processes together.
- **Alternatives**: a Redis list needs a second write after the commit; a crash between the two loses
  the run, so a repair job over PostgreSQL would be needed anyway. FastAPI `BackgroundTasks` keeps
  nothing after a restart and has no limit. Celery is a framework for a queue of two.

## 2. Where runs execute

- **Decision**: worker threads started by the FastAPI lifespan, one per allowed run. Each run gets its
  own event loop with `asyncio.run`.
- **Rationale**: the MCP client is async and our database code is sync. In its own thread, a database
  call of a run never blocks the web server's event loop. One process is enough for the demo.
- **Alternatives**: tasks on the web server's loop would need `to_thread` around every query. A
  separate worker process is the better choice at a larger scale and needs no code change except how
  the threads are started.

## 3. Groq calls

- **Decision**: `AsyncGroq` with `max_retries=0`, `tool_choice="required"`, `reasoning_effort`,
  `max_completion_tokens`, and temperature 0.2. The loop itself handles every failure.
- **Rationale**: the SDK's own retries are invisible, and FR-011 wants every AI call in the trace.
- Failures by typed exception, most specific first:

  | Exception | Result type | What the loop does |
  |---|---|---|
  | `APITimeoutError`, `APIConnectionError` | `connection_error` | ends the attempt, temporary |
  | `RateLimitError` | `rate_limited` | waits for `retry-after` when it fits in the attempt, otherwise ends it, temporary |
  | `APIStatusError` 400 with `failed_generation` in the error body | `invalid_tool_call` | tells the model and continues |
  | `APIStatusError` 5xx | `service_error` | ends the attempt, temporary |
  | any other `GroqError` | `request_refused` | ends the attempt, not temporary |

- `finish_reason` is read first. `length` is a cut-off answer: nothing in it is used, and the model is
  told. An answer without a tool call ends the attempt as "no recommendation".
- `openai/gpt-oss-120b` makes one tool call per answer (no parallel tool use). The loop still answers
  every `tool_call_id`, because other models may send several.
- `strict: true`: the documentation shows it in a function schema and lists the model as supported.
  It stays off until a live test confirms that Groq accepts it for our tools, because a refusal would
  turn every run into "refer to human". Our own validation is needed either way.
- The `reasoning` field is stored in the trace and not sent back to the model.

## 4. MCP client behaviour

Tried out with `mcp` 2.4.1 from a worker thread with its own event loop:

| Situation | What the client does |
|---|---|
| the tool raises | a result with `is_error` true; the next call works |
| slower than `read_timeout_seconds` | `RequestTimeoutError`; the next call works |
| the server process dies | `ConnectionClosedError` on this and every later call |
| the program does not exist, or nothing listens at the URL | an error from `async with`, inside an `ExceptionGroup` for HTTP |

- **Decision**: one connection per attempt, made with the client of feature 002. A failure while connecting
  does not end the attempt: every bureau tool then answers "temporarily unavailable".
- Two changes in that client came out of these tests. Over HTTP it now passes
  `keep_open_on_network_error=True`: without it, a lost connection cancelled everything that ran inside the
  client's context, so one bureau problem ended the attempt. And it now closes the SDK client with the
  exception that is being handled, because closing it as if nothing had happened can hang.
- The loop returns its result instead of raising through the client's context, because its task group
  wraps exceptions in an `ExceptionGroup`.

## 5. MCP tools as Groq function tools

- **Decision**: the adapter lists the bureau's tools and turns each expected one into a Groq function
  definition with the bureau's description and **no parameters**. The NIK and name are added by the
  system when the tool is called.
- **Rationale**: FR-003. A model that cannot send a NIK cannot look up another person.
- When the bureau cannot be reached, the definitions use our own descriptions, so the model always has
  the same 5 tools. Tools the bureau offers beyond the expected three are ignored.

## 6. Applicant text

- **Decision**: the first message holds the application as JSON inside `<application_data>` tags, and
  `<` inside the JSON is written as `\u003c`. Before that, identifiers are masked and the applicant's
  own full name is replaced by `[nama]`.
- **Rationale**: the text cannot close the tag and stays valid JSON. Protection does not depend on
  this: tools, their targets, and the final check are the same whatever the text says.
- **Limit**: only the full name as submitted is replaced, not a nickname.

## 7. Amounts and percentages in reasons

- **Decision**: a reason is refused when it contains a percent sign or "persen", "Rp", "rupiah", or
  "IDR", an amount word (`ribu`, `juta`, `miliar`, and their short forms), a number with a separator,
  or a number of 5 or more digits. "30 hari" or "12 bulan" stays allowed.
- Also refused: a rule name that does not exist (`R9`), and 8 or more words in a row that also appear
  in our instructions (FR-004).

## 8. When the policy or the AI service is not usable

- Without `GROQ_API_KEY` runs still start and end at once as "refer to human", so the flow works on a
  laptop without a key.
- If the policy file is invalid at the final check, the run ends as "refer to human" without a final
  check, and an officer then needs a note to approve (feature 004).
