# Contract: Configuration, addresses, and spans

## New settings

| Variable | Default | Meaning |
|---|---|---|
| `PUBLIC_DEMO` | `false` | one-click sign-in, notices, daily reset. **The reset deletes applications.** |
| `REDIS_URL` | empty | daily counters. Without it there is no visitor limit and no AI budget |
| `REDIS_KEY_PREFIX` | `loan-agent:` | start of every key |
| `VISITOR_DAILY_LIMIT` | `3` | submissions per visitor and day |
| `AI_DAILY_TOKEN_BUDGET` | `150000` | tokens per day |
| `AI_DAILY_USD_BUDGET` | `0.50` | US dollars per day at list prices |
| `TRUSTED_PROXIES` | `0` | how many proxies in front of the app add to `X-Forwarded-For` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | empty | where both services send spans. Without it nothing is sent |

With `PUBLIC_DEMO=true` the app starts only if `REDIS_URL` and `SESSION_SECRET` are set, `OFFICER_KEYS` has
`officer-a` and `officer-b`, and `AGENT_MAX_RUNS` is 1.

## Addresses

| Address | Access | Answer |
|---|---|---|
| `GET /health` | everyone | 200 `{"status": "ok"}` once the app has started |
| `POST /konsol/masuk/demo` | everyone, only with `PUBLIC_DEMO` | session of `officer-a` or `officer-b` |
| `POST /ajukan`, `POST /applications` | everyone | 429 when the visitor's limit is reached |

JSON body of the 429: `{"errors": [{"field": null, "code": "visitor_limit", "message": "…"}]}`

## Messages (Indonesian)

| When | Text |
|---|---|
| Visitor limit reached | Batas 3 pengajuan per hari untuk satu pengunjung sudah tercapai. Anda dapat mengirim pengajuan lagi besok mulai pukul 00.00 WIB. Status pengajuan dan konsol petugas tetap dapat dibuka. |
| AI budget used up (confirmation, status) | Kuota AI untuk hari ini sudah habis, jadi pengajuan ini langsung diperiksa oleh petugas. Peninjauan AI berjalan lagi besok mulai pukul 00.00 WIB. |
| Unknown reference in the public demo | …Data demo dihapus setiap hari pukul 00.00 WIB, jadi pengajuan dari hari sebelumnya sudah tidak ada. |

## Span attributes

| Attribute | On |
|---|---|
| `loan.application_id`, `loan.run_id`, `loan.outcome` | `agent_run` |
| `loan.attempt` | `attempt` |
| `loan.result` | every step |
| `gen_ai.operation.name`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.output_tokens` | `chat` |
| `gen_ai.operation.name`, `gen_ai.tool.name` | `execute_tool` |

A step that failed has the status `ERROR` with its result as the description. No span has an input, an output,
a name, or a NIK.
