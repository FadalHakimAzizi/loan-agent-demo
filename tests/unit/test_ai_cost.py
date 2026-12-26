"""The approximate cost: recorded tokens times the list prices, never a float."""

from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.ai_cost import PriceError, load_prices
from app.settings import Settings

PRICES = """
checked_on: 2026-12-26
source: https://example.com
usd_per_million_tokens:
  big: {input: "0.33", cached_input: "0.17", output: "0.71"}
"""


def write(path: Path, content: str) -> Path:
    file = path / "prices.yaml"
    file.write_text(content, encoding="utf-8")
    return file


def test_cached_tokens_are_part_of_the_input(tmp_path: Path) -> None:
    prices = load_prices(write(tmp_path, PRICES))
    cost = prices.cost("big", input=1_000_000, cached_input=400_000, output=100_000)
    # 600,000 at 0.33, 400,000 at 0.17, and 100,000 at 0.71 for a million.
    assert cost == Decimal("0.198") + Decimal("0.068") + Decimal("0.071")
    assert prices.cost("big", input=0, cached_input=0, output=0) == 0


def test_a_model_without_a_price_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(PriceError, match="other"):
        load_prices(write(tmp_path, PRICES)).cost("other", input=1, cached_input=0, output=0)


@pytest.mark.parametrize(
    "content",
    [
        PRICES.replace('"0.33"', "0.33"),  # A float.
        PRICES.replace('"0.33"', '"-1"'),
        PRICES.replace('"0.33"', '"cheap"'),
        PRICES.replace("checked_on: 2026-12-26", ""),
        PRICES.replace(', output: "0.71"', ""),
        PRICES + "extra: 1",
        "",
        "a: [",
    ],
)
def test_an_invalid_price_file_is_refused(tmp_path: Path, content: str) -> None:
    with pytest.raises(PriceError):
        load_prices(write(tmp_path, content))


def test_a_missing_price_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PriceError):
        load_prices(tmp_path / "missing.yaml")


def test_the_default_models_have_a_price() -> None:
    settings = Settings(_env_file=None, database_url="postgresql://unused")
    prices = load_prices(settings.ai_prices_path)
    for model in (settings.llm_model, settings.injection_check_model):
        assert prices.cost(model, input=1000, cached_input=0, output=1000) > 0
