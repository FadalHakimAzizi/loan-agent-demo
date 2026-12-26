"""The approximate cost of AI calls: recorded token counts times the list prices (spec 005, FR-008).

The prices are in config/ai_prices.yaml, together with the date they were checked.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

type Price = Annotated[Decimal, Field(ge=0)]

_MILLION = Decimal(1_000_000)


class PriceError(Exception):
    """The price file is missing or invalid, or it has no price for a model."""


class ModelPrice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input: Price
    cached_input: Price
    output: Price

    @field_validator("*", mode="before")
    @classmethod
    def refuse_a_float(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError("write a price as a string")
        return value


class PriceList(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checked_on: date
    source: str
    usd_per_million_tokens: dict[str, ModelPrice]

    def cost(self, model: str, *, input: int, cached_input: int, output: int) -> Decimal:
        """In US dollars, not rounded. The provider counts cached tokens as part of the input."""
        price = self.usd_per_million_tokens.get(model)
        if price is None:
            raise PriceError(f"There is no price for the model {model}.")
        return (
            (input - cached_input) * price.input
            + cached_input * price.cached_input
            + output * price.output
        ) / _MILLION


def load_prices(path: Path) -> PriceList:
    try:
        return PriceList.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValidationError) as exc:
        raise PriceError(f"The price file {path} cannot be used: {exc}") from exc
