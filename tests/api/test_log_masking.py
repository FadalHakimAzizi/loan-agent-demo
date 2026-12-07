from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.applications import evaluate_application
from app.domain.rules import CreditInfo
from tests.api.test_submit_application import APPLICATION_BODY


def test_logs_acceptance_and_reevaluation_without_applicant_identifiers(
    client: TestClient, db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    nik = APPLICATION_BODY["nik"]
    phone = "+62 800-0000-0000"
    created = client.post("/applications", json={**APPLICATION_BODY, "purpose": f"Telepon {phone}"})
    assert created.status_code == 201
    application_id = UUID(created.json()["id"])
    result = evaluate_application(
        db_session, application_id, CreditInfo(existing_monthly_installments=0, source="test")
    )
    assert client.get(f"/applications/{application_id}").status_code == 200

    assert "Application accepted" in caplog.text
    assert "nik=************1234" in caplog.text
    assert "outcome=incomplete" in caplog.text
    assert "Evaluation stored" in caplog.text
    assert "sequence=2" in caplog.text
    assert f"policy_version={result.policy_version}" in caplog.text
    assert nik not in caplog.text
    assert phone not in caplog.text


@pytest.mark.parametrize(
    ("field", "value", "expected_code"),
    [
        ("nik", "9912345678901234", "nik_format"),
        ("birth_date", "9999-01-01", "future_date"),
        ("purpose", "Telepon +62 800-0000-0000 " + "x" * 500, "string_too_long"),
    ],
)
def test_logs_only_field_and_code_for_invalid_values(
    client: TestClient, caplog: pytest.LogCaptureFixture, field: str, value: str, expected_code: str
) -> None:
    response = client.post("/applications", json={**APPLICATION_BODY, field: value})
    assert response.status_code == 422
    assert "Application request rejected" in caplog.text
    assert field in caplog.text
    assert expected_code in caplog.text
    assert value not in caplog.text
    assert "+62 800-0000-0000" not in caplog.text
    assert APPLICATION_BODY["nik"] not in caplog.text
