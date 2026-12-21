"""The licence gate (D109): a source is public only when its catalogue entry says `redistribute: true`.

The evidence behind a licence (`confirmed` or `inferred`) is carried to the cards and the sources table but
does not gate: the owner's "public all inclusive" replaced D93's override list, so there is no override file.
The gate only narrows: nothing here can make a source more public than its entry allows.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from minetl.core.canon import digest
from minetl.core.errors import IdError
from minetl.core.ids import Kind, Urn, from_urn, to_urn
from minetl.core.sourceinfo import SourceInfo
from minetl.core.status import Destination
from minetl.policy.ports import GateItem

# From widest to narrowest.
_ORDER = (Destination.PUBLIC, Destination.LINK_ONLY, Destination.WITHHELD)
_SENSITIVITY = {"link_only": Destination.LINK_ONLY, "withheld": Destination.WITHHELD}


def narrowest(destinations: Iterable[Destination]) -> Destination:
    """The most restrictive of several verdicts; an empty set is `withheld` (nothing vouches for it)."""
    found = set(destinations)
    return max(found, key=_ORDER.index) if found else Destination.WITHHELD


class RedistributeGate:
    """Implements `policy.ports.Gate` from the catalogue's source entries."""

    def __init__(self, sources: Mapping[str, SourceInfo]) -> None:
        self._sources = dict(sources)
        self._policy = digest(
            {
                sid: {"redistribute": s.redistribute, "licence": s.licence, "evidence": s.licence_evidence}
                for sid, s in sorted(self._sources.items())
            }
        )

    @property
    def policy_sha256(self) -> str:
        return self._policy

    def destination(self, item: GateItem) -> Destination:
        verdict = Destination.PUBLIC if self._allows(item.urn) else Destination.WITHHELD
        if item.sensitivity is not None:
            verdict = narrowest([verdict, _SENSITIVITY.get(item.sensitivity, Destination.WITHHELD)])
        return verdict

    def _allows(self, urn: Urn) -> bool:
        if urn.kind is not Kind.SOURCE:
            return False
        try:
            source = self._sources.get(from_urn(urn).machine_id)
        except IdError:
            return False
        return source is not None and source.redistribute is True

    def of_sources(self, source_ids: Iterable[str], *, sensitivity: str | None = None) -> Destination:
        """The narrowest verdict over the sources whose rows a table holds. No sources means withheld."""
        verdicts = [
            self.destination(GateItem(urn=to_urn(Kind.SOURCE, sid), sensitivity=sensitivity))
            for sid in sorted(set(source_ids))
        ]
        return narrowest(verdicts)
