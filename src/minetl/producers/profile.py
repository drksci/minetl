"""The `site_profile` producer: what a site's statements, taken together, say about it, by the existing rule.

A derived producer over the `site`, `site_member` and `statement` rows and one table resource (the MINOCC database's
`resources`). The rule, its columns and their types are the ones of the current pipeline
(`facets/derive/profile.py` and `catalog/minetl/facets/derive/site_profile.yaml`); this only gives it its inputs and
says which licences a row rests on.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc  # pyright: ignore[reportMissingTypeStubs]

from minetl.contracts import Origin
from minetl.facets.derive.profile import site_profile
from minetl.facets.linkrows import int_text
from minetl.facets.ports import RunContext
from minetl.facets.spec import FacetSpec, load_facets
from minetl.producers.spec import Output, ProducerSpec

SITE_PROFILE = ProducerSpec(
    id="site_profile",
    version=1,
    outputs=(Output("site_profile", id=("site_id",), origin=Origin.DERIVED),),
    cost="cpu",
)
RESOURCES_SOURCE = "au_qld_minocc_db"  # the source whose `resources` table says a site has a resource estimate
RESOURCES = "resources"


def profile_spec(catalog: Path) -> FacetSpec:
    """The facet file that names the columns, what each rests on and its type."""
    return load_facets(catalog / "minetl" / "facets")["derive/site_profile"]


def rule_files(catalog: Path) -> list[Path]:
    """The catalogue files the rule reads: its facet file and the vocabularies it looks terms up in."""
    columns = profile_spec(catalog).executors[0].params["columns"]
    vocabularies = sorted({str(c["lookup"]["vocabulary"]) for c in columns if "lookup" in c})
    return [
        catalog / "minetl" / "facets" / "derive" / "site_profile.yaml",
        *(catalog / "ontology" / f"{v}.yaml" for v in vocabularies),
    ]


def rule_reads(catalog: Path) -> tuple[list[str], list[str], str]:
    """What a caller need give the rule: the attributes whose statements it reads, the statement columns it and the
    licences look at, and the key column of the resources table. All from the facet file."""
    attributes: set[str] = set()
    columns = {"attribute", "site_namespace", "site_key", "source_id", "origin", "confidence"}
    key_column = ""
    for column in profile_spec(catalog).executors[0].params["columns"]:
        if "keys" in column:  # a flag from a source table, not from statements
            key_column = str(column["key_column"])
            continue
        attributes.update(column["attributes"])
        take = str(column.get("take", "v_text"))
        columns.add("of_term" if take == "of_term_code" else take)
        columns.update(column.get("where") or {})
        if column.get("term_code"):
            columns.add("v_term_code")
    return sorted(attributes), sorted(columns), key_column


def _licences(
    profile: pa.Table,
    sites: pa.Table,
    members: pa.Table,
    statements: pa.Table,
    params: Mapping[str, Any],
    licences: Mapping[str, str],
) -> list[str | None]:
    """A row rests on its site's sources and on every source whose statements a column of the rule reads."""
    attributes = sorted({a for c in params["columns"] for a in c.get("attributes", [])})
    named = statements.select(["attribute", "site_namespace", "site_key", "source_id"])  # no other column is copied
    read = named.filter(pc.is_in(named["attribute"], value_set=pa.array(attributes)))
    subjects = read.group_by(["site_namespace", "site_key", "source_id"]).aggregate([]).to_pylist()

    of_subject: dict[tuple[str, str | None], set[str]] = {}
    for r in subjects:
        subject = (str(r["site_namespace"]), int_text(r["site_key"]))
        of_subject.setdefault(subject, set()).add(licences[str(r["source_id"])])

    of_site: dict[str, set[str]] = {}
    held: str | None
    site_licences = zip(sites["site_id"].to_pylist(), sites["licence"].to_pylist(), strict=True)
    for site_id, held in cast("zip[tuple[str, str | None]]", site_licences):
        of_site[site_id] = set(held.split(" AND ")) if held else set()
    for site_id, namespace, key in zip(*(members[c].to_pylist() for c in ("site_id", "namespace", "key")), strict=True):
        of_site.setdefault(str(site_id), set()).update(of_subject.get((str(namespace), int_text(key)), set[str]()))

    out: list[str | None] = []
    for site_id, has_resource in zip(profile["site_id"].to_pylist(), profile["has_resource"].to_pylist(), strict=True):
        found = set(of_site.get(str(site_id), set[str]()))
        if has_resource:
            found.add(licences[RESOURCES_SOURCE])
        out.append(" AND ".join(sorted(found)) or None)
    return out


def site_profile_rows(
    sites: pa.Table,
    members: pa.Table,
    statements: Sequence[pa.Table],
    resources: pa.Table,
    *,
    catalog: Path,
    licences: Mapping[str, str],
) -> dict[str, pa.Table]:
    """`sites`, `members` and `statements` are the `site` and `statement` producers' rows, `resources` the table of
    `RESOURCES_SOURCE`, `licences` every source's SPDX id."""
    spec = profile_spec(catalog)
    params = spec.executors[0].params
    every = pa.concat_tables([s.replace_schema_metadata(None) for s in statements])
    ctx = RunContext(
        facet="derive/site_profile",
        catalog_dir=catalog,
        now=datetime(1970, 1, 1, tzinfo=UTC),  # a producer reads no clock, and this rule asks for none
        params=params,
    )
    rows = site_profile(ctx, {"sites": sites, "members": members, "statements": every, RESOURCES: resources})
    # the declared types: a column no site has a value for would otherwise have none
    schema = pa.schema([pa.field(c, spec.outputs.arrow_schema().field(c).type) for c in spec.outputs.columns])
    rows = rows.cast(schema)
    licence = _licences(rows, sites, members, every, params, licences)
    return {"site_profile": rows.append_column("licence", pa.array(licence, pa.string()))}
