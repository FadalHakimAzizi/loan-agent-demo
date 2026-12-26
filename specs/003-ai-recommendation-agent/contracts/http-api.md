# Contract: HTTP API Changes

No new endpoint. `POST /applications` answers as before, with status `submitted`; the run starts
afterwards. `GET /applications/{id}` (officers only, feature 004) gets two new fields.

```json
{
  "recommendation": {
    "decision": "refer_to_human",
    "source": "replaced_by_system",
    "reasons": [{"text": "Riwayat pembayaran baik.", "cites": ["R4"]}],
    "original_decision": "approve",
    "replacement_reason": "Rekomendasi AI untuk menyetujui diganti karena aturan R3 tidak terpenuhi.",
    "failure_code": null,
    "failure_reason": null,
    "final_check_sequence": 2,
    "created_at": "2026-12-26T03:01:10Z"
  },
  "agent_run": {
    "status": "ended",
    "ended_as": "submitted",
    "model": "openai/gpt-oss-120b",
    "started_at": "2026-12-26T03:00:58Z",
    "ended_at": "2026-12-26T03:01:10Z",
    "input_tokens": 0,
    "cached_input_tokens": 0,
    "output_tokens": 0,
    "trace": [
      {
        "sequence": 1, "attempt": 1, "kind": "ai_call", "name": "openai/gpt-oss-120b", "result": "ok",
        "input": {}, "output": {}, "reasoning": null,
        "started_at": "2026-12-26T03:00:58Z", "duration_ms": 0,
        "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0
      }
    ]
  }
}
```

- Both are `null` while the application waits. During a run, `agent_run` shows the steps so far.
- After the usage limit was reached, `agent_run` is `null` and the recommendation has the source
  `system_fallback` with `failure_code` `usage_limit`.
- `final_check_sequence` is the `sequence` of the evaluation in `evaluations` that is the final check.
- `failure_reason` and `replacement_reason` are Indonesian. The numbers above are placeholders.
