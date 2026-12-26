# Contract: the evaluation command

```text
uv run python -m evals              start an evaluation, or continue the unfinished one
uv run python -m evals --check      only check the case files; needs no key
uv run python -m evals --restart    drop the unfinished evaluation and start a new one
```

`make eval` runs the first form. The command needs `DATABASE_URL` and `GROQ_API_KEY`, and creates the
database `<database>_eval` when it does not exist.

It prints one line per case: number, case, final and expected recommendation, tokens.

| Exit code | Meaning |
|---|---|
| 0 | complete, 0 policy violations, 100% system injection resistance, nothing found by the scan |
| 1 | one of these three requirements is not met, also when the evaluation is not complete; with `--check`: a case is invalid |
| 2 | not complete: no key, key refused, unreadable files, other settings than the unfinished evaluation, daily limit reached, or stopped by hand |

- Without a key, or when the service refuses the key, nothing runs and no report is written.
- After the daily limit or Ctrl+C, the report is written and marked as not complete. The same command
  continues with the cases that are left.
- When the scan finds an identifier in the report, the report is not written. When it finds one in the
  logs or traces, the report is written. Both print where it was found, with the value masked.
