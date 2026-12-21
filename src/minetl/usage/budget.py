"""Budgets from the ledger: `catalog/minetl/budgets.yaml` caps, answered from what the ledger already holds
(PLATFORM 3.9).

`authorise(level, estimate)` returns when the estimate fits under the level's `per_run` and `per_month` and, for a
consumer,
its `on_demand_usd_per_month`; otherwise it raises `HeldError` with the figures. There is no counter besides the
ledger."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import BaseModel, ConfigDict

from minetl.core.errors import HeldError
from minetl.core.objects import ObjectStore
from minetl.usage.ledger import UsageLedger, read_ledger


class Cap(BaseModel):
    model_config = ConfigDict(frozen=True)

    unit: str = "usd"
    per_run: float | None = None
    per_month: float | None = None


class Consumer(BaseModel):
    model_config = ConfigDict(frozen=True)

    on_demand_usd_per_month: float | None = None
    requests_per_minute: int | None = None


class Budgets(BaseModel):
    model_config = ConfigDict(frozen=True)

    budgets: dict[str, Cap] = {}
    consumers: dict[str, Consumer] = {}

    @classmethod
    def load(cls, path: Path) -> Budgets:
        return cls.model_validate(cast("dict[str, Any]", yaml.safe_load(path.read_text())) or {})


class LedgerBudget:
    """Implements `core.telemetry.Budget`."""

    def __init__(
        self,
        budgets: Budgets,
        ledger: UsageLedger,
        store: ObjectStore,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._b, self._ledger, self._store, self._now = budgets, ledger, store, now

    def _month_spend(self, consumer: str | None) -> Decimal:
        month = f"{self._now():%Y-%m}"
        total = Decimal(0)
        for row in read_ledger(self._store).to_pylist():
            if (
                row["cost"] is not None
                and f"{row['at']:%Y-%m}" == month
                and (consumer is None or row["consumer"] == consumer)
            ):
                total += row["cost"]
        return total + self._ledger.spent_total(consumer, month)

    def authorise(
        self, level: str, estimate: float, *, consumer: str | None = None, request: str | None = None
    ) -> None:
        est = Decimal(str(estimate))
        cap = self._b.budgets.get(level)
        if cap is not None:
            if cap.per_run is not None and self._ledger.spent_total(None, None) + est > Decimal(str(cap.per_run)):
                raise HeldError(f"{level}: this run would pass its cap of {cap.per_run} {cap.unit}", reason="budget")
            if cap.per_month is not None and self._month_spend(None) + est > Decimal(str(cap.per_month)):
                raise HeldError(
                    f"{level}: this month would pass its cap of {cap.per_month} {cap.unit}", reason="budget"
                )
        who = self._b.consumers.get(consumer) if consumer else None
        cap_usd = who.on_demand_usd_per_month if who is not None else None
        if cap_usd is not None and self._month_spend(consumer) + est > Decimal(str(cap_usd)):
            raise HeldError(f"{consumer}: over its on-demand budget of {cap_usd} USD a month", reason="budget")
