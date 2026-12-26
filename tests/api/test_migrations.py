"""The first migration creates the schema of data-model.md, including its database checks."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.api.helpers import pending


def test_migration_creates_the_three_tables(db_engine: Engine):
    tables = set(inspect(db_engine).get_table_names())
    assert {"applications", "evaluations", "rule_results"} <= tables


def test_rule_results_have_one_row_per_rule_per_evaluation(db_engine: Engine):
    primary_key = inspect(db_engine).get_pk_constraint("rule_results")
    assert primary_key["constrained_columns"] == ["evaluation_id", "rule_code"]


INSERT_APPLICATION = text(
    """
    INSERT INTO applications (id, full_name, nik, birth_date, monthly_income, requested_amount,
        tenor_months, purpose, status, submitted_at, application_date)
    VALUES (gen_random_uuid(), 'Budi Santoso', :nik, '1996-05-14', 10000000, 20000000, 12,
        'Modal usaha', 'submitted', now(), current_date)
    """
)


def test_database_accepts_a_synthetic_nik(db_session: Session):
    db_session.execute(INSERT_APPLICATION, {"nik": "0012345678901234"})
    db_session.commit()


@pytest.mark.parametrize("nik", ["1234567890123456", "001234567890123X"])
def test_database_rejects_a_nik_that_is_not_synthetic(db_session: Session, nik: str):
    with pytest.raises(IntegrityError, match="ck_applications_nik_format"):
        db_session.execute(INSERT_APPLICATION, {"nik": nik})
    db_session.rollback()


def test_models_and_migrations_describe_the_same_schema(db_engine: Engine):
    config = Config("alembic.ini")
    with db_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.check(config)


def test_migration_0003_can_be_undone_and_gives_old_applications_a_history(db_session: Session):
    config = Config("alembic.ini")
    connection = db_session.connection()
    config.attributes["connection"] = connection
    command.downgrade(config, "0002")
    db_session.execute(INSERT_APPLICATION, {"nik": "0012345678901234"})
    command.upgrade(config, "head")

    history = db_session.execute(
        text(
            "SELECT s.sequence, s.from_status, s.to_status, s.actor, "
            "s.changed_at = a.submitted_at AS at_submission "
            "FROM status_changes s JOIN applications a ON a.id = s.application_id"
        )
    ).all()
    assert [tuple(row) for row in history] == [(1, None, "submitted", "system", True)]
    db_session.rollback()


def test_migration_0004_can_be_undone(db_session: Session):
    config = Config("alembic.ini")
    config.attributes["connection"] = db_session.connection()
    command.downgrade(config, "0003")
    assert "agent_runs" not in inspect(db_session.connection()).get_table_names()
    command.upgrade(config, "head")
    db_session.rollback()


def test_migration_0005_can_be_undone_and_marks_reviewed_applications(db_session: Session):
    config = Config("alembic.ini")
    connection = db_session.connection()
    config.attributes["connection"] = connection
    command.downgrade(config, "0004")
    db_session.execute(INSERT_APPLICATION, {"nik": "0012345678901234"})
    db_session.execute(INSERT_APPLICATION, {"nik": "0012345678905678"})
    db_session.execute(
        text(
            "INSERT INTO recommendations "
            "(application_id, decision, source, reasons, failure_code, created_at) "
            "SELECT id, 'refer_to_human', 'system_fallback', '[]', 'usage_limit', now() "
            "FROM applications WHERE nik = '0012345678901234'"
        )
    )
    command.upgrade(config, "head")
    flags = db_session.execute(
        text(
            "SELECT nik, injection_check, injection_checked_at IS NOT NULL "
            "FROM applications ORDER BY nik"
        )
    ).all()
    assert [tuple(row) for row in flags] == [
        ("0012345678901234", "not_checked", True),
        ("0012345678905678", None, False),
    ]
    db_session.rollback()


@pytest.mark.parametrize(
    ("change", "constraint"),
    [
        ("injection_check = 'approved', injection_checked_at = now()", "injection_check_values"),
        ("injection_check = 'no_sign'", "injection_check_has_time"),
        ("injection_checked_at = now()", "injection_check_has_time"),
    ],
)
def test_database_rejects_an_invalid_injection_check(
    db_session: Session, change: str, constraint: str
):
    db_session.execute(INSERT_APPLICATION, {"nik": "0012345678901234"})
    with pytest.raises(IntegrityError, match=constraint):
        db_session.execute(text(f"UPDATE applications SET {change}"))
    db_session.rollback()


INSERT_RUN = text(
    "INSERT INTO agent_runs (id, application_id, status, model, started_at, input_tokens, "
    "cached_input_tokens, output_tokens) "
    "VALUES (gen_random_uuid(), :id, 'in_progress', 'test', now(), 0, 0, 0)"
)
INSERT_RECOMMENDATION = text(
    """
    INSERT INTO recommendations (application_id, run_id, decision, source, original_decision,
        reasons, replacement_reason, failure_code, final_check_id, created_at)
    SELECT :id, r.id, :decision, :source, :original, '[]', :replacement, :failure, e.id, now()
    FROM agent_runs r JOIN evaluations e ON e.application_id = r.application_id
    WHERE r.application_id = :id AND e.identity_result IS NOT NULL
    """
)


def test_the_database_refuses_a_second_run(db_session: Session):
    application_id = pending(db_session)
    db_session.execute(INSERT_RUN, {"id": application_id})
    with pytest.raises(IntegrityError, match="uq_agent_runs_application_id"):
        db_session.execute(INSERT_RUN, {"id": application_id})


@pytest.mark.parametrize(
    ("source", "original", "replacement", "failure"),
    [
        ("system_fallback", None, None, "connection_error"),
        ("replaced_by_system", "approve", "Alasan.", None),
        ("ai", "reject", None, None),
        ("ai", None, None, None),
    ],
)
def test_the_database_refuses_an_approve_that_is_not_the_ai_recommendation(
    db_session: Session, source: str, original: str | None, replacement: str | None, failure
):
    application_id = pending(db_session)
    db_session.execute(INSERT_RUN, {"id": application_id})
    with pytest.raises(IntegrityError, match="ck_recommendations_"):
        db_session.execute(
            INSERT_RECOMMENDATION,
            {
                "id": application_id,
                "decision": "approve",
                "source": source,
                "original": original,
                "replacement": replacement,
                "failure": failure,
            },
        )
