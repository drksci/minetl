"""The versioned price book (`catalog/minetl/prices.yaml`): quantity in, cost out, in one place."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import cast

import yaml
from pydantic import BaseModel, ConfigDict

from minetl.core.canon import digest


class Price(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    meter: str
    model: str | None = None
    endpoint: str | None = None  # of a model's answers: the endpoint whose price this is
    per: float = 1.0
    usd: float


class PriceBook(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: str
    currency: str = "USD"
    prices: tuple[Price, ...] = ()
    sha256: str = ""

    @classmethod
    def load(cls, path: Path) -> PriceBook:
        raw = cast("dict[str, object]", yaml.safe_load(path.read_text()))
        book = cls.model_validate({**raw, "sha256": digest(raw)})  # pyright: ignore[reportArgumentType]
        return book

    def price_of(self, meter: str, model: str | None, endpoint: str | None = None) -> Price | None:
        """With an endpoint, the row of this model at it and no other: the same name elsewhere has another price."""
        rows = [p for p in self.prices if p.meter == meter and p.endpoint == endpoint]
        exact = [p for p in rows if p.model == model and model is not None]
        fallback = [p for p in rows if p.model is None and endpoint is None]
        found = exact or fallback
        return found[0] if found else None

    def cost(self, meter: str, quantity: float, model: str | None, endpoint: str | None = None) -> Decimal | None:
        price = self.price_of(meter, model, endpoint)
        if price is None:
            return None
        return Decimal(str(quantity)) / Decimal(str(price.per)) * Decimal(str(price.usd))
