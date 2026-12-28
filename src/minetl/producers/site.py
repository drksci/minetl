"""Joins the records of every source that registers mine sites into one list of sites.

The `site` producer, by the existing registry, unchanged. A derived producer over all `statement` partitions. Its
memory is the data itself: the `site` and `site_alias` rows it is given as the previous ones, which keep site ids
stable.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pyarrow as pa

from minetl.contracts import Origin
from minetl.contracts.states import Cost
from minetl.producers.spec import Output, ProducerSpec
from minetl.registry.sites import MatchRule, RegisterSource, build_registry
from minetl.sources.catalogue import SourceEntry
from minetl.sources.harmonise import site_namespaces, site_tables

SITE = ProducerSpec(
    id="site",
    version=2,
    outputs=(
        Output("site", id=("site_id",), origin=Origin.DERIVED),
        # One row per subject and source that lists it; no source for a key only another record states (`same_as`).
        Output("site_member", id=("member_uid", "source_id"), optional_id=("source_id",), origin=Origin.DERIVED),
        Output("site_conflict", id=("site_id", "attribute"), origin=Origin.DERIVED),
        Output("site_alias", id=("alias_id",), origin=Origin.DERIVED),
    ),
    cost=Cost.CPU,
)


def register_source(entry: SourceEntry, mapping: Mapping[str, Any]) -> RegisterSource:
    """What the registry needs to know of a source (the rule of `jobs.harmonise.register_source`)."""
    match = entry.identity.match if entry.identity is not None else None
    return RegisterSource(
        source_id=entry.source_id,
        priority=entry.priority,
        tables=site_tables(mapping),  # pyright: ignore[reportArgumentType]
        namespaces=site_namespaces(mapping, entry.source_id),  # pyright: ignore[reportArgumentType]
        match=MatchRule(match.within_m, match.copied_within_m) if match is not None else None,
    )


def _licence(sources: Sequence[str] | None, licences: Mapping[str, str]) -> str | None:
    """An SPDX expression for a row drawn from several sources: every source's licence applies."""
    found = sorted({licences[s] for s in sources or ()})
    return " AND ".join(found) if found else None


def _with_surviving_anchors(
    sites: pa.Table | None, aliases: pa.Table | None, statements: pa.Table, register: Sequence[RegisterSource]
) -> pa.Table | None:
    """The previous sites, each whose anchor record is no longer listed anchored to another record it had, by the best
    source. The registry leads a site's old id to wherever its anchor record is now, so without this a site that
    others still name would change its id with no redirect when the source that gave it goes."""
    if sites is None or aliases is None:
        return sites
    tables = {(r.source_id, table) for r in register for table in r.tables}
    rows: Any = statements.select(["source_id", "source_table", "site_key"])
    found = rows.group_by(["source_id", "source_table", "site_key"]).aggregate([]).to_pylist()
    listed = {f"{r['source_id']}:{r['site_key']}" for r in found if (r["source_id"], r["source_table"]) in tables}
    priority = {r.source_id: r.priority for r in register}
    heirs: dict[str, tuple[int, str, int, str]] = {}
    for a in aliases.to_pylist():
        if a["alias_kind"] == "native" and (record := str(a["alias_id"])) in listed:
            heir = (priority[a["source_id"]], str(a["source_id"]), len(record), record)
            heirs[a["site_id"]] = min(heir, heirs.get(a["site_id"], heir))
    anchors = [
        heirs[site][-1] if anchor not in listed and site in heirs else anchor
        for site, anchor in zip(sites["site_id"].to_pylist(), sites["anchor_uid"].to_pylist(), strict=True)
    ]
    return sites.set_column(sites.schema.get_field_index("anchor_uid"), "anchor_uid", pa.array(anchors, pa.string()))


def site_rows(
    statements: Sequence[pa.Table],
    register: Sequence[RegisterSource],
    *,
    previous_sites: pa.Table | None,
    previous_aliases: pa.Table | None,
    licences: Mapping[str, str],
) -> dict[str, pa.Table]:
    stated = pa.concat_tables([s.replace_schema_metadata(None) for s in statements])
    registry = build_registry(
        stated,
        list(register),
        previous_sites=_with_surviving_anchors(previous_sites, previous_aliases, stated, register),
        previous_aliases=previous_aliases,
    )
    sites = registry.sites
    site_licence = [_licence(s, licences) for s in sites["sources"].to_pylist()]
    by_site = dict(zip(sites["site_id"].to_pylist(), site_licence, strict=True))

    def of_site(table: pa.Table) -> pa.Array:
        return pa.array([by_site.get(s) for s in table["site_id"].to_pylist()], pa.string())

    return {
        "site": sites.append_column("licence", pa.array(site_licence, pa.string())),
        "site_member": registry.members.append_column("licence", of_site(registry.members)),
        "site_conflict": registry.conflicts.append_column("licence", of_site(registry.conflicts)),
        "site_alias": registry.aliases.append_column("licence", of_site(registry.aliases)),
    }
