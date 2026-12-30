"""A price is of a model at an endpoint."""

from __future__ import annotations

from decimal import Decimal

import pytest

from minetl.usage.pricebook import Price, PriceBook
from rebuild.unify.fixtures import CATALOG, SETTINGS

pytestmark = pytest.mark.fast

METER = "ai.input_tokens"
BOOK = PriceBook(
    version="t",
    prices=(
        Price(meter=METER, endpoint="here", model="one", usd=0),
        Price(meter=METER, endpoint="there", model="one", usd=2),
        Price(meter=METER, usd=9),
    ),
)


def test_the_same_model_at_two_endpoints_has_two_prices() -> None:
    assert (BOOK.cost(METER, 3, "one", "here"), BOOK.cost(METER, 3, "one", "there")) == (Decimal(0), Decimal(6))


def test_a_model_with_no_row_at_its_endpoint_has_no_price_and_no_fallback() -> None:
    assert BOOK.cost(METER, 1, "one", "elsewhere") is None and BOOK.cost(METER, 1, "other", "here") is None


def test_every_row_of_a_models_answers_names_an_endpoint_of_the_settings() -> None:
    rows = [p for p in PriceBook.load(CATALOG / "minetl" / "prices.yaml").prices if p.meter.startswith("ai.")]
    assert rows and {p.endpoint for p in rows} <= set(SETTINGS.endpoints)
