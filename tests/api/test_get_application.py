from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.applications import evaluate_application
from app.db.models import Application
from app.domain.rules import CreditInfo
from tests.api.test_submit_application import APPLICATION_BODY


def test_retrieves_all_evaluations_in_sequence(
    client: TestClient,
    db_session: Session,
    fixed_now: datetime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = client.post("/applications", json=APPLICATION_BODY)
    assert created.status_code == 201
    submitted = created.json()
    application_id = UUID(submitted["id"])
    first_review_at = fixed_now + timedelta(seconds=1)
    second_review_at = fixed_now + timedelta(seconds=2)
    evaluation_times = iter([first_review_at, second_review_at])
    monkeypatch.setattr("app.applications.get_now", lambda: next(evaluation_times))
    for existing_installments in [0, 2_700_000]:
        evaluate_application(
            db_session,
            application_id,
            CreditInfo(
                credit_score=720,
                current_days_overdue=0,
                existing_monthly_installments=existing_installments,
                source="test",
            ),
        )

    response = client.get(f"/applications/{application_id}")
    assert response.status_code == 200
    detail = response.json()
    assert list(detail)[:3] == ["id", "status", "latest_evaluation"]
    latest = detail.pop("latest_evaluation")
    evaluations = detail.pop("evaluations")
    assert [change["to_status"] for change in detail.pop("status_history")] == ["submitted"]
    for part in ("injection_check", "recommendation", "agent_run", "decision", "disbursement"):
        assert detail.pop(part) is None
    assert APPLICATION_BODY["nik"] not in response.text
    assert detail == {
        **{field: value for field, value in APPLICATION_BODY.items() if field != "nik"},
        "id": str(application_id),
        "nik_masked": "************1234",
        "status": "submitted",
        "submitted_at": "2026-11-29T03:00:00Z",
        "application_date": "2026-11-29",
    }
    assert [evaluation["sequence"] for evaluation in evaluations] == [1, 2, 3]
    assert [datetime.fromisoformat(evaluation["evaluated_at"]) for evaluation in evaluations] == [
        fixed_now,
        first_review_at,
        second_review_at,
    ]
    assert evaluations[0] == {
        **submitted["evaluation"],
        "evaluated_at": "2026-11-29T03:00:00Z",
        "credit": None,
    }
    assert [evaluation["outcome"] for evaluation in evaluations] == [
        "incomplete",
        "passed",
        "failed",
    ]
    assert [evaluation["debt_service_ratio_percent"] for evaluation in evaluations] == [
        None,
        "18.34",
        "45.34",
    ]
    for evaluation in evaluations:
        assert evaluation["policy_version"] == submitted["evaluation"]["policy_version"]
        assert evaluation["installment"] == 1_833_600
        assert [rule["rule"] for rule in evaluation["rules"]] == [
            "R1",
            "R2",
            "R3",
            "R4",
            "R5",
            "R6",
            "R7",
        ]
        assert all(rule["reason"] for rule in evaluation["rules"])
    assert evaluations[2]["credit"] == {
        "credit_score": 720,
        "current_days_overdue": 0,
        "existing_monthly_installments": 2_700_000,
        "source": "test",
    }
    failed_rule = evaluations[2]["rules"][2]
    assert failed_rule["result"] == "fail"
    assert failed_rule["compared"] == {"debt_service_ratio": "0.45336"}
    assert failed_rule["threshold"] == {"max_debt_service_ratio": "0.40"}
    assert "45,34%" in failed_rule["reason"]
    assert latest == {
        "sequence": 3,
        "outcome": "failed",
        "deciding_rules": [{"rule": "R3", "result": "fail", "reason": failed_rule["reason"]}],
    }


@pytest.mark.parametrize(
    ("income", "credit_score", "overdue", "outcome", "expected_rules"),
    [
        (10_000_000, 720, 0, "passed", []),
        (10_000_000, None, 0, "incomplete", ["R4"]),
        (0, None, 31, "failed", ["R2", "R3", "R5"]),
    ],
)
def test_latest_evaluation_lists_rules_that_decided_its_outcome(
    client: TestClient,
    db_session: Session,
    income: int,
    credit_score: int | None,
    overdue: int,
    outcome: str,
    expected_rules: list[str],
) -> None:
    created = client.post("/applications", json={**APPLICATION_BODY, "monthly_income": income})
    assert created.status_code == 201
    application_id = UUID(created.json()["id"])
    credit = CreditInfo(
        credit_score=credit_score,
        current_days_overdue=overdue,
        existing_monthly_installments=0,
        source="test",
    )
    evaluate_application(db_session, application_id, credit)

    response = client.get(f"/applications/{application_id}")
    assert response.status_code == 200
    detail = response.json()
    summary = detail["latest_evaluation"]
    assert summary["sequence"] == detail["evaluations"][-1]["sequence"] == 2
    assert summary["outcome"] == outcome
    assert [rule["rule"] for rule in summary["deciding_rules"]] == expected_rules
    history = {rule["rule"]: rule for rule in detail["evaluations"][-1]["rules"]}
    for rule in summary["deciding_rules"]:
        assert rule["result"] == ("fail" if outcome == "failed" else "not_evaluated")
        assert rule["reason"] == history[rule["rule"]]["reason"]


@pytest.mark.parametrize(
    ("income", "credit_fields", "expected_ratio"),
    [
        (10_000_000, {"credit_score": 720}, None),
        (0, {"credit_score": 720, "existing_monthly_installments": 0}, None),
        (10_000_000, {"existing_monthly_installments": 0}, "18.34"),
    ],
)
def test_nullable_ratio_and_partial_credit(
    client: TestClient,
    db_session: Session,
    income: int,
    credit_fields: dict[str, int],
    expected_ratio: str | None,
) -> None:
    created = client.post("/applications", json={**APPLICATION_BODY, "monthly_income": income})
    assert created.status_code == 201
    application_id = UUID(created.json()["id"])
    credit = CreditInfo.model_validate({"source": "bureau", **credit_fields})
    evaluate_application(db_session, application_id, credit)

    response = client.get(f"/applications/{application_id}")
    assert response.status_code == 200
    review = response.json()["evaluations"][1]
    assert review["debt_service_ratio_percent"] == expected_ratio
    assert review["credit"] == {
        "credit_score": None,
        "current_days_overdue": None,
        "existing_monthly_installments": None,
        **credit_fields,
        "source": "bureau",
    }


def test_masking_free_text_leaves_the_stored_application_intact(
    client: TestClient, db_session: Session
) -> None:
    nik = APPLICATION_BODY["nik"]
    phone = "+62 800-0000-0000"
    original_name = f"Budi Contoh ({nik})"
    original_purpose = f"NIK {nik}, telepon {phone}."
    created = client.post(
        "/applications",
        json={**APPLICATION_BODY, "full_name": original_name, "purpose": original_purpose},
    )
    assert created.status_code == 201
    application_id = UUID(created.json()["id"])

    response = client.get(f"/applications/{application_id}")
    assert response.status_code == 200
    assert nik not in response.text
    assert phone not in response.text
    assert response.json()["full_name"] == "Budi Contoh (************1234)"
    assert response.json()["purpose"] == "NIK ************1234, telepon *********0000."
    stored = db_session.get(Application, application_id)
    assert stored is not None
    assert stored.full_name == original_name
    assert stored.purpose == original_purpose


def test_unknown_and_malformed_identifiers_have_the_same_not_found_body(
    client: TestClient,
) -> None:
    assert client.post("/applications", json=APPLICATION_BODY).status_code == 201
    unknown = client.get(f"/applications/{uuid4()}")
    malformed = client.get("/applications/not-a-uuid")
    assert unknown.status_code == malformed.status_code == 404
    assert (
        unknown.json()
        == malformed.json()
        == {"errors": [{"field": None, "code": "not_found", "message": "Application not found."}]}
    )
