# Contract: the injection check

## Request

One Chat Completions request to `INJECTION_CHECK_MODEL`, without tools:

- system message: fixed instructions with a definition and examples in Indonesian and English;
- user message: `{"purpose": "..."}`, with the applicant's name, any 16-digit number, and any phone
  number masked. Nothing else about the applicant is sent.
- `response_format`: strict JSON schema `{"possible_injection": boolean}`.

## Results

| Result | When |
|---|---|
| `possible_injection` | the model answered `true` |
| `no_sign` | the model answered `false` |
| `not_checked` | no key, no run, no answer within the time limit, any error of the service, an answer that cannot be read, or a run that was interrupted before the check |

The check is not repeated. Whatever the result is, the review goes on in the same way.

## Trace

First step of the run: `kind` `injection_check`, `name` the model, `result` one of the three above,
`input` the masked purpose, and for `not_checked` the reason as `problem` in `output`. It has token counts.

Without an AI service key there is no AI call and so no trace step; the result is only stored with the
application.

## `GET /applications/{id}`

```json
{ "injection_check": { "result": "no_sign", "checked_at": "2026-12-26T03:00:58Z" } }
```

`null` while no run has got this far. Only officers can read it, like the rest of this endpoint.
