"""The facets stage of the ingest Job: every procedural facet whose inputs the Job can have, over every site.

Which facets run is read from the catalogue, never listed: a facet is planned unless an executor is `infer` (AI
facets run only as on-demand requests, D145), it reads a table that is not the registry's, or a source it reads has
no extractor; anything that depends on an unplanned facet is unplanned too, and the reason is kept. The sources the
planned facets read, beyond the published ones, are extracted too, so the facets find them in the source layer.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from minetl.facets.executors import load_builtin
from minetl.facets.spec import REQUEST_GROUPS, FacetSpec, load_facets
from minetl.sources.catalogue import load_entry

AI_EXECUTOR = "infer"
BUILT = ("registry/", "harmonised/", "ids/")  # tables the Job builds before its facets run
CAPTURED = "imagery/"  # tables `minetl capture-views` leaves in the Job's home: planned when their file is there


@dataclass(frozen=True)
class FacetPlan:
    specs: dict[str, FacetSpec]  # the planned facets, by id
    skipped: dict[str, str]  # facet id -> why it is not planned

    @property
    def facet_ids(self) -> tuple[str, ...]:
        return tuple(self.specs)

    @property
    def sources(self) -> tuple[str, ...]:
        """Every source the planned facets read."""
        return tuple(sorted({b.source for s in self.specs.values() for b in s.inputs if b.source}))

    def extra_sources(self, published: Collection[str]) -> tuple[str, ...]:
        return tuple(s for s in self.sources if s not in published)

    def sources_of(self, facet_id: str, registry_sources: Collection[str]) -> tuple[str, ...]:
        """The sources a facet's output rests on, through the facets it reads; a registry table rests on the
        published sources (the gate asks each one whether it may be redistributed)."""
        seen: set[str] = set()
        out: set[str] = set()
        stack = [facet_id]
        while stack:
            spec = self.specs[stack.pop()]
            if spec.facet_id in seen:
                continue
            seen.add(spec.facet_id)
            for b in spec.inputs:
                if b.source:
                    out.add(b.source)
                elif b.table:
                    out.update(registry_sources)
                elif b.facet:
                    stack.append(b.facet)
        # A facet that reads no source (the vocabulary) is minetl's own: it rests on what the registry rests on.
        return tuple(sorted(out or registry_sources))


def _blocker(spec: FacetSpec, catalog: Path, extractable: Collection[str], home: Path | None) -> str | None:
    if spec.group in REQUEST_GROUPS:
        return "runs only when a request names it (the site dossier of the listed sites)"
    if any(e.kind == AI_EXECUTOR for e in spec.executors):
        return "answered by on-demand requests, not the weekly Job"
    for b in spec.inputs:
        if b.optional and b.table:  # may be absent (an enhancement written on demand): read as empty, never blocks
            continue
        if b.table and b.table.startswith(CAPTURED):
            if home is None or not (home / f"{b.table}.parquet").is_file():
                return "not captured yet: run minetl capture-views"
        elif b.table and not b.table.startswith(BUILT):
            return f"reads {b.table}, which the Job does not build"
        if b.source:
            try:
                kind = load_entry(catalog, b.source).kind
            except Exception:
                return f"reads {b.source}, which the catalogue lacks"
            if kind not in extractable:
                return f"reads {b.source}, whose connector kind {kind!r} has no extractor yet"
    return None


def plan_facets(catalog: Path, extractable: Collection[str], home: Path | None = None) -> FacetPlan:
    load_builtin()
    specs = load_facets(catalog / "minetl" / "facets")
    skipped = {fid: why for fid, s in specs.items() if (why := _blocker(s, catalog, extractable, home))}
    changed = True
    while changed:  # whatever depends on a facet that does not run does not run
        changed = False
        for fid, spec in specs.items():
            if fid in skipped:
                continue
            needs = {*spec.depends_on, *(b.facet for b in spec.inputs if b.facet)}
            if gone := sorted(n for n in needs if n in skipped or n not in specs):
                skipped[fid] = f"depends on {gone[0]}, which does not run"
                changed = True
    return FacetPlan({fid: s for fid, s in specs.items() if fid not in skipped}, dict(sorted(skipped.items())))
