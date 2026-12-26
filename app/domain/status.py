"""Application statuses and the only changes allowed between them (spec 004, Status transitions).

A change is checked together with the actor who makes it: only an officer can approve, reject, or
disburse, so neither the system nor the AI agent can (FR-014).
"""

from typing import Literal

Status = Literal["submitted", "in_review", "pending_approval", "approved", "rejected", "disbursed"]
Actor = Literal["system", "agent", "officer"]

# Current status -> statuses the system or the agent run may move it to (feature 003).
SYSTEM_CHANGES: dict[Status, set[Status]] = {
    "submitted": {"in_review", "pending_approval"},
    "in_review": {"pending_approval"},
}
# Current status -> new status and the officer action that leads to it.
OFFICER_ACTIONS: dict[Status, dict[Status, str]] = {
    "pending_approval": {"approved": "approve", "rejected": "reject"},
    "approved": {"disbursed": "disburse"},
}


class InvalidTransition(Exception):
    """The requested change is not in the transition table; nothing was changed."""

    def __init__(self, current: Status, target: Status) -> None:
        self.current = current
        self.target = target
        self.message = _refusal_message(current, target)
        super().__init__(self.message)


def check_transition(current: Status, target: Status, actor: Actor) -> None:
    allowed = OFFICER_ACTIONS if actor == "officer" else SYSTEM_CHANGES
    if target not in allowed.get(current, ()):
        raise InvalidTransition(current, target)


def _refusal_message(current: Status, target: Status) -> str:
    already = "already " if current == target else ""
    message = f"The application is {already}{current}. "
    if current in OFFICER_ACTIONS:
        message += f"Allowed actions: {', '.join(OFFICER_ACTIONS[current].values())}."
    elif current in SYSTEM_CHANGES:
        message += "No officer action is allowed until the review ends."
    else:
        message += "No action is allowed."
    if target == "disbursed" and current not in ("approved", "disbursed"):
        message += " Only approved applications can be disbursed."
    return message
