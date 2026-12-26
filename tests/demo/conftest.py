import json
from collections.abc import Iterator

import pytest

from app.settings import get_settings
from tests.agent.conftest import agent  # noqa: F401  (a fixture)
from tests.conftest import OFFICER_KEYS, UsageStore
from tests.web.conftest import visitor  # noqa: F401  (a fixture)


@pytest.fixture
def public_demo(usage_store: UsageStore) -> Iterator[UsageStore]:
    """The settings of the public demo. Ask for it after `visitor`: a started app would reset."""
    usage_store.configure(
        PUBLIC_DEMO="true",
        SESSION_SECRET="test-only-session-secret-0123456789",
        OFFICER_KEYS=json.dumps(OFFICER_KEYS),
        AGENT_MAX_RUNS=1,
    )
    yield usage_store
    get_settings.cache_clear()
