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
    per: float = 1.0
    above_prompt_tokens: float = 0  # the price of a request whose prompt is longer than this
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

    def price_of(self, meter: str, model: str | None, *, prompt_tokens: float = 0) -> Price | None:
        exact = [p for p in self.prices if p.meter == meter and p.model == model and model is not None]
        exact = [p for p in exact if not p.above_prompt_tokens or prompt_tokens > p.above_prompt_tokens]
        exact.sort(key=lambda p: -p.above_prompt_tokens)
        fallback = [p for p in self.prices if p.meter == meter and p.model is None]
        found = exact or fallback
        return found[0] if found else None

    def cost(self, meter: str, quantity: float, model: str | None, *, prompt_tokens: float = 0) -> Decimal | None:
        price = self.price_of(meter, model, prompt_tokens=prompt_tokens)
        if price is None:
            return None
        return Decimal(str(quantity)) / Decimal(str(price.per)) * Decimal(str(price.usd))
