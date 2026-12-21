from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict

from minetl.core.ids import Urn
from minetl.core.status import Destination


class GateItem(BaseModel):
    """What the gate needs to decide about one file or row set."""

    model_config = ConfigDict(frozen=True)

    urn: Urn
    licence: str | None = None
    sensitivity: str | None = None


class Gate(Protocol):
    """The only place licence and sensitivity decide where an item may go.

    Contract: `destination(item)` returns `public`, `withheld` or `link_only`. Invariants: it only
    narrows, never widens, what a source allows. Errors: an unknown licence means `withheld`, not an
    exception. Versioning: the hash of the policy file is recorded in each edition.
    """

    def destination(self, item: GateItem) -> Destination: ...
