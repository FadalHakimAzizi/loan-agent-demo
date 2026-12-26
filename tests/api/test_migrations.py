"""The first migration creates the schema of data-model.md, including its database checks."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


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
