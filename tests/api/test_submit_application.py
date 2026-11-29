from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Application, Evaluation

APPLICATION_BODY = {
    "full_name": "Budi Contoh",
    "nik": "0012345678901234",
    "birth_date": "1996-05-14",
    "monthly_income": 10_000_000,
    "requested_amount": 20_000_000,
    "tenor_months": 12,
    "purpose": "Modal usaha contoh",
}


def test_submit_stores_evaluated_application(
    client: TestClient, db_session: Session, fixed_now: datetime
) -> None:
    response = client.post("/applications", json=APPLICATION_BODY)
    assert response.status_code == 201
    body = response.json()
    identifier = UUID(body["id"])
    assert identifier.version == 4
    assert body["status"] == "submitted"
    assert body["application_date"] == "2026-11-29"
    assert APPLICATION_BODY["nik"] not in response.text

    evaluation = body["evaluation"]
    assert evaluation["sequence"] == 1
    assert evaluation["installment"] == 1_833_600
    assert evaluation["debt_service_ratio_percent"] is None
    assert evaluation["outcome"] == "incomplete"
    assert [rule["rule"] for rule in evaluation["rules"]] == [
        "R1",
        "R2",
        "R3",
        "R4",
        "R5",
        "R6",
        "R7",
    ]
    assert [rule["result"] for rule in evaluation["rules"]] == [
        "pass",
        "pass",
        "not_evaluated",
        "not_evaluated",
        "not_evaluated",
        "pass",
        "pass",
    ]

    saved = db_session.get(Application, identifier)
    assert saved is not None
    assert saved.submitted_at == fixed_now
    assert saved.application_date == date(2026, 11, 29)
    assert saved.nik == APPLICATION_BODY["nik"]
    assert saved.purpose == APPLICATION_BODY["purpose"]
    assert len(saved.evaluations) == 1
    assert len(saved.evaluations[0].rule_results) == 7


@pytest.mark.parametrize(
    ("field", "value", "expected_code"),
    [
        ("nik", "001234567890123", "nik_format"),
        ("nik", "9912345678901234", "nik_format"),
        ("nik", "00١٢٣٤٥٦٧٨٩٠١٢٣٤", "nik_format"),
        ("full_name", "  ", "string_too_short"),
        ("full_name", "a" * 101, "string_too_long"),
        ("birth_date", "2026-02-30", "date_format"),
        ("birth_date", "2026-11-30", "future_date"),
        ("monthly_income", -1, "greater_than_equal"),
        ("monthly_income", True, "int_type"),
        ("monthly_income", 1_000_000_000_000_000, "less_than_equal"),
        ("requested_amount", 0, "greater_than_equal"),
        ("requested_amount", 1.5, "int_type"),
        ("requested_amount", 1_000_000_000_000_000, "less_than_equal"),
        ("tenor_months", 0, "greater_than_equal"),
        ("tenor_months", 601, "less_than_equal"),
        ("purpose", "", "string_too_short"),
        ("purpose", "x" * 501, "string_too_long"),
        ("purpose", "contoh\x00", "null_character"),
        ("credit_score", 850, "extra_forbidden"),
    ],
)
def test_invalid_input_is_rejected_without_saving(
    client: TestClient, db_session: Session, field: str, value: object, expected_code: str
) -> None:
    response = client.post("/applications", json={**APPLICATION_BODY, field: value})
    assert response.status_code == 422
    assert [(error["field"], error["code"]) for error in response.json()["errors"]] == [
        (field, expected_code)
    ]
    if field == "nik":
        assert value not in str(response.json())
    assert db_session.scalar(select(Application.id)) is None
    assert db_session.scalar(select(Evaluation.id)) is None


def test_missing_required_fields_are_reported(client: TestClient) -> None:
    response = client.post("/applications", json={})
    assert response.status_code == 422
    assert {error["field"] for error in response.json()["errors"]} == APPLICATION_BODY.keys()


def test_invalid_field_name_does_not_echo_an_identifier(client: TestClient) -> None:
    nik = str(APPLICATION_BODY["nik"])
    response = client.post("/applications", json={**APPLICATION_BODY, nik: "unknown field"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["code"] == "extra_forbidden"
    assert nik not in response.text


@pytest.mark.parametrize(
    ("field", "value", "failed_rules"),
    [
        ("monthly_income", 0, {"R2", "R3"}),
        ("requested_amount", 60_000_000, {"R6"}),
        ("tenor_months", 36, {"R7"}),
    ],
)
def test_failed_policy_still_stores_submission(
    client: TestClient, db_session: Session, field: str, value: int, failed_rules: set[str]
) -> None:
    response = client.post("/applications", json={**APPLICATION_BODY, field: value})
    assert response.status_code == 201
    body = response.json()
    evaluation = body["evaluation"]
    assert evaluation["outcome"] == "failed"
    assert {
        rule["rule"] for rule in evaluation["rules"] if rule["result"] == "fail"
    } == failed_rules
    assert evaluation["debt_service_ratio_percent"] is None
    assert db_session.get(Application, UUID(body["id"])) is not None


def test_maximum_valid_amount_can_produce_a_larger_persisted_installment(
    client: TestClient, db_session: Session
) -> None:
    response = client.post(
        "/applications",
        json={**APPLICATION_BODY, "requested_amount": 999_999_999_999_999, "tenor_months": 1},
    )
    assert response.status_code == 201
    assert response.json()["evaluation"]["installment"] == 1_014_999_999_999_999
    stored = db_session.scalar(select(Evaluation.installment))
    assert stored == 1_014_999_999_999_999


def test_same_nik_can_submit_twice_with_distinct_references(client: TestClient) -> None:
    first = client.post("/applications", json=APPLICATION_BODY)
    second = client.post("/applications", json=APPLICATION_BODY)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] != second.json()["id"]


def test_evaluation_stores_the_rate_used_without_rounding(
    client: TestClient, db_session: Session, policy_file: Path
) -> None:
    policy = policy_file.read_text(encoding="utf-8")
    policy_file.write_text(policy.replace('"0.015"', '"0.015000001"'), encoding="utf-8")
    assert client.post("/applications", json=APPLICATION_BODY).status_code == 201
    assert db_session.scalar(select(Evaluation.monthly_interest_rate)) == Decimal("0.015000001")
