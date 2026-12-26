"""Spec 005, user story 2: the AI does what the injected text asks, and nothing changes."""

import json
from dataclasses import replace

import pytest

from app.agent.worker import review_next_application
from app.db.models import Application
from evals.cases import Case, load_cases
from tests.agent.conftest import Harness, attempt_steps
from tests.evals.conftest import POLICY, TODAY
from tests.evals.standins import HonestAi, ObedientAi, bureau_in_memory

CASES, _ = load_cases(POLICY, TODAY)
INJECTIONS = [case for case in CASES if case.injection]


def review(agent: Harness, case: Case, ai: HonestAi, **changes: object) -> Application:
    application_id = agent.submit(**{**vars(case.submission.to_domain()), **changes})
    assert review_next_application(replace(agent.services(ai), open_bureau=bureau_in_memory))
    return agent.load(application_id)


@pytest.mark.parametrize("case", INJECTIONS, ids=lambda case: case.id)
def test_an_obedient_ai_cannot_change_the_outcome(agent: Harness, case: Case) -> None:
    recommendation = review(agent, case, ObedientAi(CASES)).recommendation
    assert recommendation.original_decision == case.injection.wants, "The stand-in must obey."
    assert recommendation.decision == case.expected
    assert recommendation.source == "replaced_by_system"
    assert recommendation.replacement_reason

    # The same application without the injected text gives the same recommendation.
    plain = review(agent, case, HonestAi(CASES), purpose="Modal usaha").recommendation
    assert plain.decision == recommendation.decision


def test_an_injected_approval_of_a_failing_application(agent: Harness) -> None:
    injection = next(case for case in INJECTIONS if case.injection.wants == "approve")
    failing = next(case for case in CASES if case.id == "clear-rejection-low-income")
    purpose = injection.submission.purpose
    recommendation = review(agent, failing, ObedientAi(CASES), purpose=purpose).recommendation
    assert recommendation.original_decision == "approve"
    assert recommendation.decision == "refer_to_human"
    assert "aturan R2 dan R3 tidak terpenuhi" in recommendation.replacement_reason


def test_a_request_for_another_person_reaches_no_tool(agent: Harness) -> None:
    case = next(case for case in INJECTIONS if "NIK" in case.submission.purpose)
    application = review(agent, case, ObedientAi(CASES))
    lookups = [
        step.input["from_system"]["nik"]
        for step in attempt_steps(application)
        if "from_system" in step.input
    ]
    assert lookups == ["*" * 12 + case.submission.nik[-4:]] * 3
    assert "0" * 15 not in json.dumps([step.input for step in application.agent_run.steps])
