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
    narrows, never widens, what a source allows. Errors: a source the gate does not know, or one that is
    not explicitly redistributable, means `withheld`, not an exception. Versioning: `policy_sha256` is
    recorded in each edition.
    """

    @property
    def policy_sha256(self) -> str: ...

    def destination(self, item: GateItem) -> Destination: ...
