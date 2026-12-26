# Internal Interface: Status Changes and the Final Check

Feature 003 uses these Python functions. They are not reachable over HTTP.

```python
def change_status(
    session: Session,
    application: Application,
    target: Status,
    *,
    actor: Actor,                 # "system" | "agent" | "officer"
    now: datetime,
    officer_id: str | None = None,
    note: str | None = None,
) -> None
```

- The caller has locked the application row in the current transaction and commits afterwards.
- A change that is not in the transition table, or not allowed for this actor, raises
  `InvalidTransition` and changes nothing. Only the actor `officer` can approve, reject, or disburse.
- It sets `applications.status` and adds one `status_changes` row in the same transaction.

```python
def evaluate_application(
    session, application_id, credit_info, *, identity_result: IdentityResult | None = None
) -> EvaluationResult
```

- `identity_result` (`match`, `mismatch`, `not_confirmed`) marks this evaluation as the application's
  final check. A second final check for the same application is refused by the database.
- Without it, the function works as in feature 001.
