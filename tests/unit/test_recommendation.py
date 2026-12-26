from itertools import product
from typing import get_args

import pytest

from app.domain.recommendation import (
    FAILURE_REASONS,
    FailureCode,
    Recommended,
    is_allowed,
    replacement_reason,
)
from app.domain.rules import IdentityResult, Outcome, RuleResult, RuleStatus

DECISIONS = get_args(Recommended)
IDENTITIES = get_args(IdentityResult)
OUTCOMES = get_args(Outcome.__value__)  # Outcome is a `type` alias, which get_args cannot open.

# The table "Allowed recommendations" of the specification, written out in full.
APPROVE_ALLOWED = {("match", "passed")}
REJECT_ALLOWED = {
    ("match", "failed"),
    ("not_confirmed", "failed"),
    ("mismatch", "failed"),
    ("mismatch", "passed"),
    ("mismatch", "incomplete"),
}


def test_all_27_combinations_are_covered() -> None:
    assert len(list(product(DECISIONS, IDENTITIES, OUTCOMES))) == 27


@pytest.mark.parametrize(
    ("decision", "identity", "outcome"), list(product(DECISIONS, IDENTITIES, OUTCOMES))
)
def test_every_combination_follows_the_table(
    decision: Recommended, identity: IdentityResult, outcome: Outcome
) -> None:
    expected = {
        "approve": (identity, outcome) in APPROVE_ALLOWED,
        "reject": (identity, outcome) in REJECT_ALLOWED,
        "refer_to_human": True,
    }[decision]
    assert is_allowed(decision, identity, outcome) is expected


def rules(**results: RuleStatus) -> tuple[RuleResult, ...]:
    return tuple(
        RuleResult(code, results.get(code, "pass"), {}, {}, "")
        for code in ("R1", "R2", "R3", "R4", "R5", "R6", "R7")
    )


@pytest.mark.parametrize(
    ("decision", "identity", "checked", "expected"),
    [
        ("approve", "match", rules(R3="fail"), ["menyetujui", "R3 tidak terpenuhi"]),
        ("approve", "match", rules(R3="fail", R5="fail"), ["R3 dan R5 tidak terpenuhi"]),
        ("approve", "match", rules(R4="not_evaluated"), ["R4 belum dapat dievaluasi"]),
        ("approve", "mismatch", rules(), ["identitas pemohon tidak cocok"]),
        ("approve", "not_confirmed", rules(), ["identitas pemohon belum terkonfirmasi"]),
        (
            "approve",
            "mismatch",
            rules(R1="fail", R3="not_evaluated", R4="not_evaluated", R5="not_evaluated"),
            ["tidak cocok", "R1 tidak terpenuhi", "R3, R4 dan R5 belum dapat dievaluasi"],
        ),
        ("reject", "match", rules(), ["menolak", "semua aturan R1 sampai R7 terpenuhi"]),
        ("reject", "match", rules(R4="not_evaluated"), ["tidak ada aturan yang gagal", "R4 belum"]),
    ],
)
def test_the_replacement_reason_names_the_cause(
    decision: Recommended,
    identity: IdentityResult,
    checked: tuple[RuleResult, ...],
    expected: list[str],
) -> None:
    reason = replacement_reason(decision, identity, checked)
    for part in expected:
        assert part in reason


def test_every_failure_has_an_indonesian_sentence() -> None:
    assert FAILURE_REASONS.keys() == set(get_args(FailureCode))
    assert all(reason.endswith(".") for reason in FAILURE_REASONS.values())
