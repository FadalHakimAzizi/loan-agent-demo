from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.applications import ApplicationNotFound, evaluate_application
from app.db.models import Evaluation
from app.domain.rules import CreditInfo
from tests.api.test_submit_application import APPLICATION_BODY

CREDIT = CreditInfo(
    credit_score=720, current_days_overdue=0, existing_monthly_installments=0, source="test"
)


@pytest.fixture
def application_id(client: TestClient) -> UUID:
    response = client.post("/applications", json=APPLICATION_BODY)
    assert response.status_code == 201
    return UUID(response.json()["id"])


def test_credit_evaluation_appends_new_record(db_session: Session, application_id: UUID) -> None:
    passing = evaluate_application(db_session, application_id, CREDIT)
    assert passing.outcome == "passed"
    assert passing.debt_service_ratio == Decimal("0.18336")
    assert all(rule.result == "pass" for rule in passing.rule_results)

    too_much_debt = CREDIT.model_copy(update={"existing_monthly_installments": Decimal(2_700_000)})
    failing = evaluate_application(db_session, application_id, too_much_debt)
    assert failing.outcome == "failed"
    assert failing.rule_results[2].result == "fail"
    assert "45,34%" in failing.rule_results[2].reason
    assert "40,00%" in failing.rule_results[2].reason

    saved = db_session.scalars(
        select(Evaluation)
        .where(Evaluation.application_id == application_id)
        .order_by(Evaluation.sequence)
    ).all()
    assert [evaluation.sequence for evaluation in saved] == [1, 2, 3]
    assert [evaluation.outcome for evaluation in saved] == ["incomplete", "passed", "failed"]
    assert saved[0].credit_source is None
    assert saved[0].debt_service_ratio is None
    assert saved[0].rule_results[2].result == "not_evaluated"
    assert all(len(evaluation.rule_results) == 7 for evaluation in saved)


@pytest.mark.parametrize(
    ("missing", "rule_index"),
    [("credit_score", 3), ("current_days_overdue", 4), ("existing_monthly_installments", 2)],
)
def test_missing_credit_field_only_blocks_that_rule(
    db_session: Session, application_id: UUID, missing: str, rule_index: int
) -> None:
    partial = CreditInfo.model_validate({**CREDIT.model_dump(), missing: None})
    result = evaluate_application(db_session, application_id, partial)
    assert result.outcome == "incomplete"
    assert [i for i, rule in enumerate(result.rule_results) if rule.result != "pass"] == [
        rule_index
    ]
    assert (result.debt_service_ratio is None) == (rule_index == 2)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("credit_score", 900),
        ("current_days_overdue", -1),
        ("current_days_overdue", 2_147_483_648),
        ("existing_monthly_installments", -1),
        ("existing_monthly_installments", 1.5),
        ("existing_monthly_installments", 1_000_000_000_000_000),
        ("source", "applicant"),
    ],
)
def test_invalid_credit_fields_are_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        CreditInfo.model_validate({**CREDIT.model_dump(), field: value})


def test_unknown_application_raises(db_session: Session) -> None:
    with pytest.raises(ApplicationNotFound):
        evaluate_application(db_session, uuid4(), CREDIT)


def test_large_valid_ratio_is_persisted(client: TestClient, db_session: Session) -> None:
    response = client.post("/applications", json={**APPLICATION_BODY, "monthly_income": 1})
    assert response.status_code == 201
    application_id = UUID(response.json()["id"])
    credit = CreditInfo(existing_monthly_installments=999_999_999_999_999, source="bureau")
    result = evaluate_application(db_session, application_id, credit)
    assert result.outcome == "failed"
    assert result.debt_service_ratio == Decimal("1000000001833599")
    saved = db_session.scalar(
        select(Evaluation.debt_service_ratio).where(
            Evaluation.application_id == application_id, Evaluation.sequence == 2
        )
    )
    assert saved == result.debt_service_ratio


def test_concurrent_evaluations_each_append_once(
    db_session: Session, db_engine: Engine, application_id: UUID
) -> None:
    sessions = sessionmaker(db_engine)

    def evaluate_once(_: int) -> None:
        with sessions() as session:
            evaluate_application(session, application_id, CREDIT)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(evaluate_once, range(4)))
    sequences = db_session.scalars(
        select(Evaluation.sequence)
        .where(Evaluation.application_id == application_id)
        .order_by(Evaluation.sequence)
    ).all()
    assert sequences == [1, 2, 3, 4, 5]
