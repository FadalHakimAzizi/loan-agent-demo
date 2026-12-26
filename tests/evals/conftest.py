from datetime import date
from pathlib import Path

import pytest

from app.domain.policy import load_policy
from evals.cases import Case, load_cases
from tests.agent.conftest import agent  # noqa: F401  (the harness of feature 003, as a fixture)

POLICY = load_policy(Path("config/policy.yaml"))
TODAY = date(2026, 12, 26)


@pytest.fixture(scope="session")
def cases() -> list[Case]:
    valid, _ = load_cases(POLICY, TODAY)
    return valid
