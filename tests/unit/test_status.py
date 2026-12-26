"""The transition table of spec 004: every pair of statuses, for every actor."""

from itertools import product
from typing import get_args

import pytest

from app.domain.status import Actor, InvalidTransition, Status, check_transition

ALLOWED = {
    ("submitted", "in_review"): {"system", "agent"},
    ("submitted", "pending_approval"): {"system", "agent"},
    ("in_review", "pending_approval"): {"system", "agent"},
    ("pending_approval", "approved"): {"officer"},
    ("pending_approval", "rejected"): {"officer"},
    ("approved", "disbursed"): {"officer"},
}
STATUSES = get_args(Status)
ACTORS = get_args(Actor)


def test_the_table_covers_six_statuses_and_three_actors():
    assert len(STATUSES) == 6
    assert set(ACTORS) == {"system", "agent", "officer"}


@pytest.mark.parametrize(("current", "target"), list(product(STATUSES, STATUSES)))
@pytest.mark.parametrize("actor", ACTORS)
def test_every_pair_of_statuses(current: Status, target: Status, actor: Actor):
    if actor in ALLOWED.get((current, target), set()):
        check_transition(current, target, actor)
        return
    with pytest.raises(InvalidTransition) as refused:
        check_transition(current, target, actor)
    assert current in refused.value.message


@pytest.mark.parametrize(
    ("current", "target", "message"),
    [
        ("rejected", "approved", "The application is rejected. No action is allowed."),
        ("disbursed", "disbursed", "The application is already disbursed. No action is allowed."),
        (
            "approved",
            "approved",
            "The application is already approved. Allowed actions: disburse.",
        ),
        (
            "in_review",
            "approved",
            "The application is in_review. No officer action is allowed until the review ends.",
        ),
        (
            "pending_approval",
            "disbursed",
            "The application is pending_approval. Allowed actions: approve, reject. "
            "Only approved applications can be disbursed.",
        ),
    ],
)
def test_the_message_names_the_status_and_the_allowed_actions(
    current: Status, target: Status, message: str
):
    with pytest.raises(InvalidTransition) as refused:
        check_transition(current, target, "officer")
    assert refused.value.message == message
