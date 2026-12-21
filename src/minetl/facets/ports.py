from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol

from minetl.core.ids import Urn

Row = Mapping[str, object]


class Facet(Protocol):
    """A declared computation over the data: the one unit of derivation (D151).

    Contract: given rows for each declared input, return rows of the facet's output table.
    Invariants: pure in its inputs; writes materialised data only and never a `source` value;
    memoised on the input hash, `version` and, for inference, the model. Errors: raises
    `FacetFailedError` with the reason and produces no output; a partial write never happens.
    Versioning: `version` is stamped on every output row.
    """

    @property
    def urn(self) -> Urn: ...

    @property
    def version(self) -> str: ...

    @property
    def inputs(self) -> Sequence[Urn]: ...

    @property
    def depends_on(self) -> Sequence[Urn]: ...

    def run(self, inputs: Mapping[Urn, Sequence[Row]]) -> Sequence[Row]: ...
