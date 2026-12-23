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
    version=1,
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


def site_rows(
    statements: Sequence[pa.Table],
    register: Sequence[RegisterSource],
    *,
    previous_sites: pa.Table | None,
    previous_aliases: pa.Table | None,
    licences: Mapping[str, str],
) -> dict[str, pa.Table]:
    registry = build_registry(
        pa.concat_tables([s.replace_schema_metadata(None) for s in statements]),
        list(register),
        previous_sites=previous_sites,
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
