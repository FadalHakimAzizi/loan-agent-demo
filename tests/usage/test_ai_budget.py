"""The day's AI budget in tokens and money (specs/007, FR-007 to FR-009 and SC-002)."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from redis import RedisError

from app import usage
from app.agent.ai_client import AiCallFailed, TokenUsage
from app.agent.worker import AgentServices, review_next_application, services_from_settings
from app.domain.ai_cost import PriceError, load_prices
from app.settings import get_settings
from app.usage import DailyAiBudget, UsageUnknown, ai_budget
from tests.agent.conftest import Harness
from tests.agent.fakes import CHECK_USAGE, ScriptedAi, gather_facts, submit
from tests.conftest import UsageStore
from tests.web.conftest import Browser, visible_text

BIG, SMALL = "openai/gpt-oss-120b", "openai/gpt-oss-20b"
DAY = datetime(2026, 11, 29, 16, 59, 59, tzinfo=UTC)  # One second before midnight WIB.
NEXT_DAY = datetime(2026, 11, 29, 17, 0, tzinfo=UTC)
NOTE = "Kuota AI untuk hari ini sudah habis, jadi pengajuan ini langsung diperiksa oleh petugas."


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(usage, "get_now", lambda: DAY)


def budget() -> DailyAiBudget:
    result = ai_budget(get_settings())
    assert result is not None
    return result


def used(store: UsageStore, day: str = "2026-11-29") -> dict[str, str]:
    return store.redis.hgetall(f"{store.prefix}ai:{day}")


def with_budget(agent: Harness, ai: ScriptedAi | None) -> AgentServices:
    """The services of the real app, with the stand-ins of the agent tests."""
    counters = budget()
    return replace(
        agent.services(ai, agent_max_runs=1),
        usage_allows_run=counters.allows_run,
        record_usage=counters.record,
    )


def normal_review() -> ScriptedAi:
    return ScriptedAi(*gather_facts(), submit("approve"))


def test_tokens_and_cost_add_up_exactly(usage_store: UsageStore) -> None:
    counters = budget()
    counters.record(BIG, TokenUsage(input=1_000, cached_input=400, output=50))
    counters.record(SMALL, TokenUsage(input=7, cached_input=0, output=3))
    expected = (
        600 * Decimal("0.33")
        + 400 * Decimal("0.17")
        + 50 * Decimal("0.71")
        + 7 * Decimal("0.17")
        + 3 * Decimal("0.36")
    ) / 1_000_000
    assert used(usage_store) == {"tokens": "1060", "picodollars": str(int(expected * 10**12))}
    assert 0 < usage_store.redis.ttl(f"{usage_store.prefix}ai:2026-11-29") <= 2 * 24 * 60 * 60


@pytest.mark.parametrize(
    ("limits", "tokens", "allowed"),
    [
        ({"AI_DAILY_TOKEN_BUDGET": 100, "AI_DAILY_USD_BUDGET": 1}, 99, True),
        ({"AI_DAILY_TOKEN_BUDGET": 100, "AI_DAILY_USD_BUDGET": 1}, 100, False),
        # 100 input tokens of the big model cost US$0.000033.
        ({"AI_DAILY_TOKEN_BUDGET": 1000, "AI_DAILY_USD_BUDGET": "0.0000331"}, 100, True),
        ({"AI_DAILY_TOKEN_BUDGET": 1000, "AI_DAILY_USD_BUDGET": "0.000033"}, 100, False),
        ({"AI_DAILY_TOKEN_BUDGET": 0, "AI_DAILY_USD_BUDGET": 1}, 0, False),
        ({"AI_DAILY_TOKEN_BUDGET": 100, "AI_DAILY_USD_BUDGET": 0}, 0, False),
    ],
)
def test_the_first_limit_that_is_reached_counts(
    usage_store: UsageStore, limits: dict[str, object], tokens: int, allowed: bool
) -> None:
    usage_store.configure(**limits)
    counters = budget()
    if tokens:
        counters.record(BIG, TokenUsage(input=tokens))
    assert counters.allows_run() is allowed


def test_the_counter_survives_a_restart_and_ends_with_the_day(
    usage_store: UsageStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage_store.configure(AI_DAILY_TOKEN_BUDGET=10)
    budget().record(BIG, TokenUsage(input=10))
    assert not budget().allows_run()  # A new process asks the same counters.
    monkeypatch.setattr(usage, "get_now", lambda: NEXT_DAY)
    assert budget().allows_run()


def test_every_ai_call_of_a_run_counts(usage_store: UsageStore, agent: Harness) -> None:
    agent.submit()
    assert review_next_application(with_budget(agent, normal_review()))
    # Six calls of 110 tokens each, and the injection check with the small model.
    assert used(usage_store)["tokens"] == str(6 * 110 + CHECK_USAGE.input + CHECK_USAGE.output)
    prices = load_prices(get_settings().ai_prices_path)
    cost = prices.cost(BIG, input=600, cached_input=240, output=60) + prices.cost(
        SMALL,
        input=CHECK_USAGE.input,
        cached_input=CHECK_USAGE.cached_input,
        output=CHECK_USAGE.output,
    )
    assert used(usage_store)["picodollars"] == str(int(cost * 10**12))


def test_calls_of_a_failed_run_count_too(usage_store: UsageStore, agent: Harness) -> None:
    agent.submit()
    ai = ScriptedAi(*gather_facts()[:2], AiCallFailed("request_refused", "refused"))
    assert review_next_application(with_budget(agent, ai))
    assert used(usage_store)["tokens"] == str(220 + CHECK_USAGE.input + CHECK_USAGE.output)


def test_no_run_starts_after_the_budget_is_used_up(usage_store: UsageStore, agent: Harness) -> None:
    usage_store.configure(AI_DAILY_TOKEN_BUDGET=500)
    waiting = [agent.submit(DAY), agent.submit(NEXT_DAY)]
    services = with_budget(agent, normal_review())
    assert review_next_application(services)  # It may go over the budget, and it finishes.
    assert int(used(usage_store)["tokens"]) > 500
    assert not review_next_application(services)
    reviewed, refused = (agent.load(application) for application in waiting)
    assert reviewed.recommendation.source == "ai"
    assert refused.agent_run is None
    assert refused.status == "pending_approval"
    assert refused.recommendation.failure_code == "usage_limit"


def test_a_run_that_ends_while_the_next_one_is_claimed_still_counts(agent: Harness) -> None:
    application = agent.submit()
    answers = [True, False]  # The budget was used up between the two questions.
    services = replace(
        agent.services(normal_review(), agent_max_runs=1), usage_allows_run=lambda: answers.pop(0)
    )
    assert not review_next_application(services)
    assert agent.load(application).agent_run is None


def test_applications_wait_when_the_usage_is_not_known(
    usage_store: UsageStore, agent: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    application = agent.submit()
    usage_store.configure(REDIS_URL="redis://127.0.0.1:1/0")
    with pytest.raises(UsageUnknown):
        budget().allows_run()
    assert not review_next_application(with_budget(agent, None))
    assert agent.load(application).status == "submitted"
    assert "No agent run starts" in caplog.text


def test_usage_that_redis_missed_is_counted_before_the_next_run(
    usage_store: UsageStore, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    usage_store.configure(AI_DAILY_TOKEN_BUDGET=100)
    counters = budget()
    with monkeypatch.context() as outage:

        def away() -> None:
            raise RedisError

        outage.setattr(counters._redis, "pipeline", away)
        counters.record(BIG, TokenUsage(input=60))
        counters.record(BIG, TokenUsage(input=40))
        assert "will be counted later" in caplog.text
    assert used(usage_store) == {}
    assert not counters.allows_run()
    assert used(usage_store)["tokens"] == "100"
    assert not counters.allows_run()
    assert used(usage_store)["tokens"] == "100"  # And only once.


def test_a_model_without_a_price_stops_the_app_at_start(usage_store: UsageStore) -> None:
    usage_store.configure(LLM_MODEL="unknown/model")
    with pytest.raises(PriceError, match="unknown/model"):
        services_from_settings()
    usage_store.configure(LLM_MODEL=BIG, INJECTION_CHECK_MODEL="unknown/small")
    with pytest.raises(PriceError, match="unknown/small"):
        services_from_settings()


def test_the_real_app_uses_the_counters(usage_store: UsageStore) -> None:
    services = services_from_settings()
    services.record_usage(BIG, TokenUsage(input=5))
    assert used(usage_store)["tokens"] == "5"
    usage_store.configure(AI_DAILY_TOKEN_BUDGET=5)
    assert not services_from_settings().usage_allows_run()


def test_a_price_never_needs_more_than_the_counted_decimals() -> None:
    for price in load_prices(Path("config/ai_prices.yaml")).usd_per_million_tokens.values():
        for value in (price.input, price.cached_input, price.output):
            assert value * 10**6 == int(value * 10**6)


@pytest.mark.parametrize("page", ["/ajukan/diterima/{}", "/status/{}"])
def test_the_applicant_reads_that_the_quota_is_used_up(
    usage_store: UsageStore, agent: Harness, visitor: Browser, page: str
) -> None:
    application = agent.submit()
    address = page.format(application)
    assert NOTE not in visible_text(visitor.get(address))
    usage_store.configure(AI_DAILY_TOKEN_BUDGET=0)
    # Before and after the worker has referred it to an officer.
    assert NOTE in visible_text(visitor.get(address))
    assert not review_next_application(with_budget(agent, None))
    assert agent.load(application).status == "pending_approval"
    assert NOTE in visible_text(visitor.get(address))
    # Tomorrow's quota does not change what happened to this application.
    usage_store.configure(AI_DAILY_TOKEN_BUDGET=1000)
    assert NOTE in visible_text(visitor.get(address))


def test_other_applications_do_not_mention_the_quota(
    usage_store: UsageStore, agent: Harness, visitor: Browser
) -> None:
    application = agent.submit()
    assert review_next_application(agent.services(None))  # Referred, because there is no AI key.
    usage_store.configure(AI_DAILY_TOKEN_BUDGET=0)
    assert "Kuota AI" not in visible_text(visitor.get(f"/status/{application}"))


def test_pages_work_when_the_usage_is_not_known(
    usage_store: UsageStore, agent: Harness, visitor: Browser
) -> None:
    application = agent.submit()
    usage_store.configure(REDIS_URL="redis://127.0.0.1:1/0")
    page = visitor.get(f"/status/{application}")
    assert page.status_code == 200
    assert "Kuota AI" not in page.text
