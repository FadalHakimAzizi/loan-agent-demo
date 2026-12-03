from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.applications import evaluate_application
from app.db.models import Application, Evaluation
from app.domain.policy import PolicyError
from app.domain.rules import CreditInfo
from tests.api.test_submit_application import APPLICATION_BODY

CREDIT = CreditInfo(
    credit_score=720,
    current_days_overdue=0,
    existing_monthly_installments=1_966_400,
    source="test",
)
POLICY_UNAVAILABLE = {
    "errors": [
        {
            "field": None,
            "code": "policy_invalid",
            "message": "The lending policy is invalid; see the server log.",
        }
    ]
}


def test_policy_edit_changes_only_new_evaluations(
    client: TestClient, db_session: Session, policy_file: Path
) -> None:
    created = client.post("/applications", json=APPLICATION_BODY)
    assert created.status_code == 201
    application_id = UUID(created.json()["id"])
    initial = evaluate_application(db_session, application_id, CREDIT)
    assert initial.outcome == "passed"

    before = client.get(f"/applications/{application_id}")
    assert before.status_code == 200
    original_history = before.json()["evaluations"]
    assert original_history[-1]["rules"][2]["threshold"] == {"max_debt_service_ratio": "0.40"}

    contents = policy_file.read_text(encoding="utf-8")
    policy_file.write_text(contents.replace('"0.40"', '"0.35"'), encoding="utf-8")
    updated = evaluate_application(db_session, application_id, CREDIT)
    assert updated.outcome == "failed"
    assert updated.policy_version != initial.policy_version

    after = client.get(f"/applications/{application_id}")
    assert after.status_code == 200
    history = after.json()["evaluations"]
    assert [evaluation["sequence"] for evaluation in history] == [1, 2, 3]
    assert history[:2] == original_history
    assert history[-1]["policy_version"] == updated.policy_version
    assert history[-1]["debt_service_ratio_percent"] == "38.00"
    rule = history[-1]["rules"][2]
    assert rule["rule"] == "R3"
    assert rule["result"] == "fail"
    assert rule["threshold"] == {"max_debt_service_ratio": "0.35"}
    assert "38,00%" in rule["reason"]
    assert "35,00%" in rule["reason"]


def test_invalid_policy_leaves_applications_and_their_history_unchanged(
    client: TestClient,
    db_session: Session,
    policy_file: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    created = client.post("/applications", json=APPLICATION_BODY)
    assert created.status_code == 201
    application_id = UUID(created.json()["id"])
    contents = policy_file.read_text(encoding="utf-8")
    policy_file.write_text(contents.replace("min_age: 21", "min_age: 56"), encoding="utf-8")

    rejected = client.post("/applications", json=APPLICATION_BODY)
    assert rejected.status_code == 503
    assert rejected.json() == POLICY_UNAVAILABLE
    assert "min_age must not be above max_age_at_last_installment" in caplog.text
    assert "min_age" not in rejected.text

    with pytest.raises(PolicyError, match="min_age"):
        evaluate_application(db_session, application_id, CREDIT)

    stored = client.get(f"/applications/{application_id}")
    assert stored.status_code == 200
    assert stored.json()["evaluations"] == [
        {
            **created.json()["evaluation"],
            "evaluated_at": stored.json()["submitted_at"],
            "credit": None,
        }
    ]
    assert db_session.scalar(select(func.count()).select_from(Application)) == 1
    assert db_session.scalar(select(func.count()).select_from(Evaluation)) == 1


@pytest.mark.parametrize(
    ("contents", "problem"),
    [(None, "not found"), (b"min_age: [21\n", "not valid YAML"), (b"\xff", "cannot be read")],
)
def test_unusable_policy_file_returns_503(
    client: TestClient,
    db_session: Session,
    policy_file: Path,
    caplog: pytest.LogCaptureFixture,
    contents: bytes | None,
    problem: str,
) -> None:
    if contents is None:
        policy_file.unlink()
    else:
        policy_file.write_bytes(contents)

    response = client.post("/applications", json=APPLICATION_BODY)
    assert response.status_code == 503
    assert response.json() == POLICY_UNAVAILABLE
    assert problem in caplog.text
    assert str(policy_file) not in response.text
    assert db_session.scalar(select(Application.id)) is None
    assert db_session.scalar(select(Evaluation.id)) is None
