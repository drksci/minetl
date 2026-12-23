"""The catalogue as tables, published as facets with partition `all` (NAMING.md section 2), and what the cards read.

`catalog_source`, `catalog_resource`, `catalog_facet`, `catalog_property` and `catalog_mapping` say what was authored;
`catalog_stat` holds only counts measured from the facet files of the same commit. The sources are those whose
statements are in it. The same files and catalogue always give the same rows.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from minetl.contracts import COMMON_COLUMNS, Origin, facet_partition, input_hash
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.core.arrow import parquet_bytes
from minetl.core.sourceinfo import SourceInfo
from minetl.engine.app import META_CONTENT, META_INPUT, META_PRODUCER, META_VERSION, ROW_GROUP
from minetl.engine.stamp import stamp
from minetl.producers.spec import Output, ProducerSpec
from minetl.runner.catalogue import Catalogue, licence_id, names_licence
from minetl.runner.publish import has_secret

ABOUT = {
    "site": "One row is one mine, prospect or occurrence, with the best-ranked value of each attribute",
    "statement": "One row is one value a source states about a site, with the record and column it came from",
    "site_member": "Which source records make up each site, and why they were joined",
    "site_conflict": "Attributes on which the sources of a site disagree, with every value",
    "site_alias": "Other ids that lead to a site: source records and retired site ids",
}

_TEXT = pa.string()
# each table's columns but the common ones; the first is the row's identity
TABLES: dict[str, tuple[tuple[str, pa.DataType], ...]] = {
    "catalog_source": (
        ("source_id", _TEXT),
        ("title", _TEXT),
        ("publisher", _TEXT),
        ("country", _TEXT),
        ("region", _TEXT),
        ("kind", _TEXT),
        ("url", _TEXT),
        ("cadence", _TEXT),
        ("licence_url", _TEXT),
        ("attribution", _TEXT),
    ),
    "catalog_resource": (("resource_id", _TEXT), ("source_id", _TEXT), ("name", _TEXT), ("disposition", _TEXT)),
    "catalog_facet": (
        ("facet", _TEXT),
        ("summary", _TEXT),
        ("built_by", _TEXT),
        ("built_by_version", pa.int32()),
        ("partitioned_by", _TEXT),
    ),
    "catalog_property": (
        ("property_id", _TEXT),
        ("facet", _TEXT),
        ("name", _TEXT),
        ("type", _TEXT),
        ("unit", _TEXT),
        ("label", _TEXT),
    ),
    "catalog_mapping": (
        ("mapping_id", _TEXT),
        ("source_id", _TEXT),
        ("table_name", _TEXT),
        ("column_name", _TEXT),
        ("attribute", _TEXT),
        ("crosswalk", _TEXT),
        ("rule", _TEXT),
    ),
    "catalog_stat": (
        ("stat_id", _TEXT),
        ("subject", _TEXT),  # a facet, or `record` for what each record of a source states
        ("property", _TEXT),  # none: the count of the subject itself
        ("source_id", _TEXT),  # none: every source
        ("total_count", pa.int64()),
        ("filled_count", pa.int64()),
    ),
}

CATALOG = ProducerSpec(
    id="catalog",
    version=1,
    outputs=tuple(Output(name, id=(columns[0][0],), origin=Origin.DERIVED) for name, columns in TABLES.items()),
    cost="free",
)

Row = dict[str, Any]


def _read(paths: Sequence[Path], columns: list[str]) -> Any:
    return pa.concat_tables([cast("Any", pq).read_table(p, columns=columns) for p in paths])


def _rows_in(paths: Sequence[Path]) -> int:
    return sum(int(cast("Any", pq).read_metadata(p).num_rows) for p in paths)


def _stat(
    subject: str, total: int, *, of: str | None = None, source: str | None = None, filled: int | None = None
) -> Row:
    return {
        "stat_id": f"{subject}/{of or ''}/{source or ''}",
        "subject": subject,
        "property": of,
        "source_id": source,
        "total_count": total,
        "filled_count": filled,
    }


def _columns(facet: str, paths: Sequence[Path]) -> tuple[list[tuple[str, str]], list[Row]]:
    """Each column of a facet but the common and the provenance ones, with its type; and how many rows fill it."""
    schema: Any = cast("Any", pq).read_schema(paths[0])
    total = _rows_in(paths)
    columns: list[tuple[str, str]] = []
    stats: list[Row] = []
    for name in cast("list[str]", schema.names):
        if name in COMMON_COLUMNS[1:] or "__" in name:
            continue
        columns.append((name, str(schema.field(name).type)))
        stats.append(_stat(facet, total, of=name, filled=total - int(_read(paths, [name])[name].null_count)))
    return columns, stats


def _counts(table: Any, by: str, of: str) -> dict[str, int]:
    """How many rows each value of `by` has."""
    found: Any = table.group_by([by]).aggregate([(of, "count")])
    return {r[by]: r[f"{of}_count"] for r in found.to_pylist()}


def _source_stats(files: Mapping[str, Sequence[Path]], statements: Mapping[str, Path]) -> list[Row]:
    """What each source has in the facets: its statements, its records, the sites it is in, and for each attribute how
    many of its records state it."""
    out: list[Row] = []
    record = ["site_namespace", "site_key"]
    members: Any = _read(files["site_member"], ["source_id", "site_id"])
    rows = _counts(members, "source_id", "site_id")
    sites = _counts(members.group_by(["source_id", "site_id"]).aggregate([]), "source_id", "site_id")
    for source, path in sorted(statements.items()):
        stated: Any = _read([path], [*record, "attribute"]).group_by([*record, "attribute"]).aggregate([])
        records = int(stated.group_by(record).aggregate([]).num_rows)
        out.append(_stat("statement", _rows_in([path]), source=source))
        out.append(_stat("record", records, source=source))
        out.append(_stat("site", sites.get(source, 0), source=source))
        out.append(_stat("site_member", rows.get(source, 0), source=source))
        for attribute, filled in sorted(_counts(stated, "attribute", "site_key").items()):
            out.append(_stat("record", records, of=attribute, source=source, filled=filled))
    return out


def _words(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _targets(rule: Mapping[str, Any]) -> list[str]:
    """The attributes one rule of a mapping column writes."""
    found = rule.get("map")
    out = [str(t) for t in cast("list[Any]", found)] if isinstance(found, list) else [str(found)] if found else []
    if isinstance(text := rule.get("text"), Mapping):
        spec = cast("Mapping[str, Any]", text)
        out.append(str(spec.get("attribute") or ("work_extent" if spec.get("kind") == "WORK_EXTENT" else "text")))
        for facet in cast("list[Mapping[str, Any]]", spec.get("facets") or []):
            out.extend(str(a) for a in cast("list[Any]", facet.get("attributes") or []))
    return out


def _mapped(source: str, mapping: Mapping[str, Any]) -> tuple[list[Row], list[Row]]:
    """A source's mapping as rows: the tables it names, and which column becomes which attribute."""
    resources: list[Row] = []
    lines: dict[str, Row] = {}
    for table, spec in sorted(cast("Mapping[str, Mapping[str, Any]]", mapping.get("tables") or {}).items()):
        resources.append(
            {
                "resource_id": f"{source}/{table}",
                "source_id": source,
                "name": table,
                "disposition": _words(spec.get("disposition")),
            }
        )
        for column, rules in cast("Mapping[str, Any]", spec.get("columns") or {}).items():
            for rule in cast("list[Any]", rules) if isinstance(rules, list) else [rules]:
                if not isinstance(rule, Mapping):
                    continue
                line = cast("Mapping[str, Any]", rule)
                for attribute in _targets(line):
                    key = f"{source}/{table}/{column}/{attribute}"
                    lines.setdefault(
                        key,
                        {
                            "mapping_id": key,
                            "source_id": source,
                            "table_name": table,
                            "column_name": str(column),
                            "attribute": attribute,
                            "crosswalk": _words(line.get("crosswalk")),
                            "rule": _words(line.get("rule")),
                        },
                    )
    return resources, list(lines.values())


def _source(info: SourceInfo, cadence: object) -> Row:
    return {
        "source_id": info.source_id,
        "title": info.title,
        "publisher": info.publisher,
        "country": info.country_name,
        "region": info.admin1_name,
        "kind": info.kind,
        "url": info.url if info.url and not has_secret(info.url) else None,
        "cadence": _words(cadence),
        "licence_url": info.licence_url if names_licence(info.licence) else None,
        "attribution": info.attribution,
    }


def _content(path: Path) -> str:
    footer: Any = cast("Any", pq).read_metadata(path)
    return cast("dict[bytes, bytes]", footer.metadata)[META_CONTENT.encode()].decode()


def _stamped(output: Output, rows: list[Row], infos: Mapping[str, SourceInfo], read: str) -> pa.Table:
    """A row about one source carries that source and its licence; our own words carry none that is stated."""
    rows = sorted(rows, key=lambda r: str(r[output.id[0]]))
    columns = {name: pa.array([r[name] for r in rows], kind) for name, kind in TABLES[output.name]}
    of = [r.get("source_id") for r in rows]
    columns["source"] = pa.array(of, _TEXT)
    columns["licence"] = pa.array([licence_id(infos[s].licence) if s else NOT_STATED_LICENCE for s in of], _TEXT)
    table, content = stamp(
        pa.table(columns),
        output,
        producer=CATALOG.id,
        producer_version=CATALOG.version,
        input_hash=read,
        source=None,
        licence=None,
    )
    return table.replace_schema_metadata(
        {META_CONTENT: content, META_PRODUCER: CATALOG.id, META_VERSION: str(CATALOG.version), META_INPUT: read}
    )


def catalog_tables(
    catalog: Path,
    producers: Mapping[str, ProducerSpec],
    files: Mapping[str, Path],
    infos: Mapping[str, SourceInfo],
) -> dict[str, pa.Table]:
    """The six tables, stamped. `producers` is each facet's, `files` the facet files by dataset path, and `infos` the
    sources whose statements are among them."""
    catalogue = Catalogue(catalog)
    by_facet: dict[str, list[Path]] = {}
    for path in sorted(files):
        by_facet.setdefault(path.split("/")[1], []).append(files[path])
    statements = {facet_partition(p): files[p] for p in files if p.split("/")[1] == "statement"}
    registry: Any = yaml.safe_load((catalog / "ontology" / "attributes.yaml").read_text())
    known = {str(a["id"]): a for a in registry["attributes"] if a.get("entity") == "site"}

    rows: dict[str, list[Row]] = {name: [] for name in TABLES}
    inputs = {path: _content(file) for path, file in files.items()}
    for source, info in sorted(infos.items()):
        rows["catalog_source"].append(_source(info, catalogue.raw_entry(source).get("cadence")))
        inputs[f"catalogue/{source}"] = input_hash({}, rows["catalog_source"][-1])
        plan = catalogue.source(source)
        if plan.mapping_file is not None:
            resources, lines = _mapped(source, plan.mapping)
            rows["catalog_resource"] += resources
            rows["catalog_mapping"] += lines
            inputs[f"mapping/{source}"] = plan.mapping_sha256
    for facet, paths in by_facet.items():
        spec = producers[facet]
        rows["catalog_facet"].append(
            {
                "facet": facet,
                "summary": ABOUT[facet],
                "built_by": spec.id,
                "built_by_version": spec.version,
                "partitioned_by": "source" if spec.output(facet).is_base else "all",
            }
        )
        columns, stats = _columns(facet, paths)
        for name, kind in columns:
            attribute: Row = known.get(name, {}) if facet == "site" else {}
            rows["catalog_property"].append(
                {
                    "property_id": f"{facet}/{name}",
                    "facet": facet,
                    "name": name,
                    "type": kind,
                    "unit": attribute.get("unit"),
                    "label": attribute.get("label"),
                }
            )
        rows["catalog_stat"] += [_stat(facet, _rows_in(paths)), *stats]
    rows["catalog_stat"] += _source_stats(by_facet, statements)

    labels = [[name, a.get("unit"), a.get("label")] for name, a in sorted(known.items())]
    read = input_hash(inputs, {"attributes": labels})
    return {o.name: _stamped(o, rows[o.name], infos, read) for o in CATALOG.outputs}


def catalog_bytes(table: pa.Table) -> bytes:
    meta = {k.decode(): v.decode() for k, v in (table.schema.metadata or {}).items()}
    return parquet_bytes(table, meta, row_group_size=ROW_GROUP)
