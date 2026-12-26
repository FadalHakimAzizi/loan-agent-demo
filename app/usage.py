"""Daily counters in Redis: submissions per visitor and the AI usage (spec 007, FR-006 to FR-009).

A key holds its WIB date, so a new day starts at zero, and Redis removes old keys by itself. Without
REDIS_URL nothing is counted and nothing is limited.
"""

import logging
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import ROUND_CEILING, Decimal
from functools import lru_cache
from threading import Lock

from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry
from starlette.requests import Request

from app.agent.ai_client import TokenUsage
from app.clock import get_now
from app.domain.ai_cost import PriceList, load_prices
from app.domain.dates import application_date_wib
from app.settings import Settings, get_settings, session_secret
from app.visitors import visitor_address, visitor_id

logger = logging.getLogger(__name__)

_KEEP_SECONDS = 2 * 24 * 60 * 60
# Redis counts whole numbers. A price per million tokens has at most 6 decimals, so the cost of a
# token is a whole number of picodollars and nothing is lost.
_PICODOLLARS = Decimal(10) ** 12


class VisitorLimitReached(Exception):
    """This visitor has submitted the maximum number of applications today."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        super().__init__(f"This visitor has already submitted {limit} applications today.")


class UsageUnknown(Exception):
    """Redis cannot say how much of the AI budget is used, so no run may start."""


@lru_cache
def _connect(url: str) -> Redis:
    # One retry: an idle connection may have been closed by the other side.
    return Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
        retry=Retry(NoBackoff(), 1),
    )


@contextmanager
def one_submission(request: Request, now: datetime) -> Iterator[None]:
    """Count one submission of this visitor, and take it back when it is not stored.

    Raises VisitorLimitReached before anything is stored. When Redis is away the submission goes
    on: the daily AI budget is what really limits the usage.
    """
    settings = get_settings()
    if settings.redis_url is None:
        yield
        return
    redis = _connect(settings.redis_url.get_secret_value())
    visitor = visitor_id(visitor_address(request, settings.trusted_proxies), session_secret())
    key = f"{settings.redis_key_prefix}visitor:{application_date_wib(now)}:{visitor}"
    limit = settings.visitor_daily_limit
    try:
        count, _ = redis.pipeline().incr(key).expire(key, _KEEP_SECONDS).execute()
    except RedisError as exc:
        logger.warning("A submission was not counted: %s", type(exc).__name__)
        yield
        return
    try:
        if count > limit:
            raise VisitorLimitReached(limit)
        yield
    except Exception:
        _take_back(redis, key)
        raise


def _take_back(redis: Redis, key: str) -> None:
    try:
        redis.decr(key)
    except RedisError as exc:
        logger.warning("A submission stays counted: %s", type(exc).__name__)


class DailyAiBudget:
    """The tokens and the cost of the AI calls of one WIB day, compared with their two limits."""

    def __init__(self, settings: Settings, prices: PriceList) -> None:
        self._redis = _connect(settings.redis_url.get_secret_value())
        self._prefix = settings.redis_key_prefix
        self._prices = prices
        self._max_tokens = settings.ai_daily_token_budget
        self._max_picodollars = settings.ai_daily_usd_budget * _PICODOLLARS
        # Usage that Redis has not counted yet. It is sent before the next check of the budget.
        self._unsent: deque[tuple[date, int, int]] = deque()
        self._lock = Lock()

    def record(self, model: str, usage: TokenUsage) -> None:
        """Count one AI call. It never fails, because the call has already been made."""
        cost = self._prices.cost(
            model, input=usage.input, cached_input=usage.cached_input, output=usage.output
        )
        picodollars = int((cost * _PICODOLLARS).to_integral_value(ROUND_CEILING))
        with self._lock:
            self._unsent.append((_today(), usage.input + usage.output, picodollars))
            try:
                self._send()
            except RedisError as exc:
                logger.warning("AI usage will be counted later: %s", type(exc).__name__)

    def allows_run(self) -> bool:
        with self._lock:
            try:
                self._send()
                used = self._redis.hmget(self._key(_today()), "tokens", "picodollars")
            except RedisError as exc:
                raise UsageUnknown(type(exc).__name__) from exc
        tokens, picodollars = (int(value or 0) for value in used)
        return tokens < self._max_tokens and picodollars < self._max_picodollars

    def _send(self) -> None:
        while self._unsent:
            day, tokens, picodollars = self._unsent[0]
            key = self._key(day)
            pipeline = self._redis.pipeline()
            pipeline.hincrby(key, "tokens", tokens)
            pipeline.hincrby(key, "picodollars", picodollars)
            pipeline.expire(key, _KEEP_SECONDS)
            pipeline.execute()
            self._unsent.popleft()

    def _key(self, day: date) -> str:
        return f"{self._prefix}ai:{day}"


def _today() -> date:
    return application_date_wib(get_now())


def ai_budget(settings: Settings) -> DailyAiBudget | None:
    """Raises PriceError when a model has no price, so the app does not start without a real cap."""
    if settings.redis_url is None:
        return None
    prices = load_prices(settings.ai_prices_path)
    for model in (settings.llm_model, settings.injection_check_model):
        prices.cost(model, input=0, cached_input=0, output=0)
    return DailyAiBudget(settings, prices)


def ai_quota_is_used_up() -> bool:
    """For the applicant pages, which say nothing about the quota when it is not known."""
    budget = ai_budget(get_settings())
    try:
        return budget is not None and not budget.allows_run()
    except UsageUnknown:
        return False
