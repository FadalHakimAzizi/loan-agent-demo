# Data Model: Cloud Deployment and Observability

## Table `demo_resets` (migration 0006)

| Column | Type | Meaning |
|---|---|---|
| `day` | date, primary key | the WIB day whose reset is done |
| `reset_at` | timestamptz | when it was done |

Used only with `PUBLIC_DEMO=true`. The primary key makes a second reset on one day impossible.

## Usage counters (Redis)

All keys start with `REDIS_KEY_PREFIX` and expire after two days.

| Key | Type | Content |
|---|---|---|
| `visitor:<day>:<hash>` | integer | submissions of one visitor on that WIB day |
| `ai:<day>` | hash | `tokens` and `picodollars` used on that WIB day |

- A submission is counted before it is stored and given back when it is not stored.
- `<hash>` is an HMAC-SHA256 of the visitor's address with the session secret, so Redis holds no address.

## Example applications

| Applicant (bureau profile) | Status | Prepared as |
|---|---|---|
| Contoh Riwayat Kuat | submitted | the AI reviews it |
| Contoh Tunggakan Berjalan | pending approval | final check failed on R5 |
| Contoh Riwayat Kuat Dua | approved | by officer A |
| Contoh Cicilan Tinggi Satu | rejected | by officer B, with a note |
| Contoh Batas Skor Tepat | disbursed | approved by officer A, disbursed by officer B |

The credit values are those of the bureau catalog; a test compares them.

New failure code of a recommendation: `demo_example`, "Pengajuan contoh ini disiapkan tanpa peninjauan AI."

## Trace

```text
agent_run
├── attempt 1
│   ├── chat <model>                        tokens
│   ├── execute_tool get_credit_report
│   │   └── MCP send tools/call …           MCP SDK, lending side
│   │       └── tools/call …                MCP SDK, bureau side
│   └── …
└── final_check
```

The injection check is a `chat` span directly under `agent_run`.
