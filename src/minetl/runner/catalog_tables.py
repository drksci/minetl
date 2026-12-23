"""Publishes the catalogue as tables, with counts measured from the facets published beside them.

Facets with partition `all` (NAMING.md section 2), and what the cards read. `catalog_source`, `catalog_resource`,
`catalog_facet`, `catalog_property` and `catalog_mapping` say what was authored; `catalog_stat` holds only counts
measured from the facet files of the same commit; `catalog_connector` says what the code says of each connector kind.
`catalog_source` has every entry of the catalogue, with the state `status` gives it and what the run history says of
its health; everything else is of the sources whose rows are in the commit. The same files, catalogue and history
always give the same rows.

What is authored about facets and properties is in `catalog/minetl/rebuild/facets.yaml`, checked as it is loaded;
without that file nothing is published.

A source card's fetch history is measured here too, from the `run` facet's rows in the commit (`catalog_stat`,
subject `fetch`), so it says what those rows say, as of the newest of them.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from minetl.connectors import registry
from minetl.contracts import (
    COMMON_COLUMNS,
    ContractError,
    ErrorClass,
    Origin,
    check_name,
    check_source_id,
    facet_partition,
    input_hash,
    plain,
)
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.metadata import META_CONTENT, META_INPUT, META_PRODUCER, META_VERSION
from minetl.contracts.paths import ALL
from minetl.contracts.records import RunRow
from minetl.contracts.states import Cost, PartitionedBy, RowKind, RunStatus, StatSubject
from minetl.core.arrow import parquet_bytes
from minetl.core.sourceinfo import SourceInfo
from minetl.engine.app import ROW_GROUP
from minetl.engine.stamp import stamp
from minetl.landing.check import REASONS
from minetl.landing.connector import storage_of
from minetl.producers.spec import Output, ProducerSpec
from minetl.runner.catalogue import Catalogue, licence_id, names_licence
from minetl.runner.fill import CAPPED, UNFILLED
from minetl.runner.publish import has_secret
from minetl.runner.status import State, trailing

_TEXT, _FLAG = pa.string(), pa.bool_()
_TIME = pa.timestamp("us", tz="UTC")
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
        ("summary", _TEXT),
        ("caveats", _TEXT),
        ("licence_url", _TEXT),
        ("attribution", _TEXT),
        ("storage", _TEXT),  # what is kept of it: `keep`, `reference` or `never`
        ("state", _TEXT),  # as `status` says it
        ("state_reason", _TEXT),
        ("last_checked_at", _TIME),
        ("last_ok_at", _TIME),
        ("failing_since", _TIME),
        ("last_error_class", _TEXT),
        ("last_error", _TEXT),  # our words for the class, never what a run wrote down
        ("success_rate_30d", pa.float64()),
    ),
    "catalog_resource": (("resource_id", _TEXT), ("source_id", _TEXT), ("name", _TEXT), ("disposition", _TEXT)),
    "catalog_facet": (
        ("facet", _TEXT),
        ("title", _TEXT),
        ("summary", _TEXT),
        ("caveats", _TEXT),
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
        ("summary", _TEXT),
        ("values", pa.list_(_TEXT)),
        ("content_type", _TEXT),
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
    "catalog_connector": (
        ("kind", _TEXT),
        ("summary", _TEXT),
        ("is_filled", _FLAG),
        ("not_filled_reason", _TEXT),
        ("has_contract_test", _FLAG),
        ("storage_modes", pa.list_(_TEXT)),  # the first is the default
        ("options_schema", _TEXT),  # JSON Schema, as JSON text
    ),
    "catalog_stat": (
        ("stat_id", _TEXT),
        ("subject", _TEXT),  # a facet, or `record` for what each record of a source states
        ("property", _TEXT),  # none: the count of the subject itself
        ("source_id", _TEXT),  # none: every source
        ("total_count", pa.int64()),
        ("filled_count", pa.int64()),
        ("value", _TEXT),  # what a measure that is not a count found
    ),
}

CATALOG = ProducerSpec(
    id="catalog",
    version=3,
    outputs=tuple(Output(name, id=(columns[0][0],), origin=Origin.DERIVED) for name, columns in TABLES.items()),
    cost=Cost.FREE,
)

Row = dict[str, Any]

QUANTITY_SUFFIXES = ("_m", "_usd")  # a quantity's name ends in its unit (NAMING.md section 1)
RECENT = timedelta(days=30)  # what a success rate is over
MOVING = ("last_checked_at", "last_ok_at", "success_rate_30d")  # move with every attempt, however it ends
GOOD = (RunStatus.OK, RunStatus.UNCHANGED)


class CatalogueError(ValueError):
    """The catalogue does not load; the message names what is wrong and where."""


def _text(owner: str, entry: Mapping[str, Any], key: str, *, is_required: bool = False) -> str | None:
    value = entry.get(key)
    if value is None and not is_required:
        return None
    if value is None or value == "":
        raise CatalogueError(f"{owner} has no {key}")
    if not isinstance(value, str):
        raise CatalogueError(f"{owner}: {key} is {value!r}, not a string; quote it in the YAML")
    return value


def _named(value: object, what: str, check: Callable[[str], object] = check_name) -> str:
    if not isinstance(value, str):
        raise CatalogueError(f"{what} name {value!r} is not a string; quote it in the YAML")
    try:
        check(value)
    except ContractError as exc:
        raise CatalogueError(f"{what}: {exc}") from None
    return value


def _is_texts(values: object) -> bool:
    return isinstance(values, list) and all(isinstance(v, str) for v in cast("list[object]", values))


def definitions(catalog: Path) -> tuple[dict[str, Row], dict[str, Row]]:
    """The authored facets and properties, each by name."""
    path = catalog / "minetl" / "rebuild" / "facets.yaml"
    if not path.is_file():
        raise CatalogueError("the catalogue has no minetl/rebuild/facets.yaml, which says what the facets are")
    data: Any = yaml.safe_load(path.read_text())
    facets: dict[str, Row] = {}
    for key, entry in cast("dict[object, Row]", data["facets"]).items():
        name = _named(key, "facet")
        owner = f"facet {name}"
        facets[name] = {
            "title": _text(owner, entry, "title", is_required=True),
            "summary": _text(owner, entry, "summary", is_required=True),
            "caveats": _text(owner, entry, "caveats"),
        }
    properties: dict[str, Row] = {}
    for key, entry in cast("dict[object, Row]", data["properties"]).items():
        name = _named(key, "property")
        owner = f"property {name}"
        values: Any = entry.get("values")
        if values is not None and not _is_texts(values):
            raise CatalogueError(f"{owner}: values are not all strings; quote them in the YAML")
        properties[name] = {
            "summary": _text(owner, entry, "summary", is_required=True),
            "unit": _text(owner, entry, "unit", is_required=name.endswith(QUANTITY_SUFFIXES)),
            "values": values,
            "content_type": _text(owner, entry, "content_type"),
        }
    return facets, properties


def _site_attributes(catalog: Path) -> dict[str, Row]:
    """What the ontology says of a site's attributes, in a property's keys."""
    registry: Any = yaml.safe_load((catalog / "ontology" / "attributes.yaml").read_text())
    return {
        str(a["id"]): {"summary": a.get("label"), "unit": a.get("unit"), "values": None, "content_type": None}
        for a in registry["attributes"]
        if a.get("entity") == "site" and a.get("label")
    }


def _definition(facet: str, name: str, authored: Mapping[str, Row], site: Mapping[str, Row]) -> Row:
    found = site.get(name) if facet == "site" else None
    if found is not None and name in authored:
        raise CatalogueError(f"property {name} is defined by the ontology and again in facets.yaml")
    if found is None:
        found = authored.get(name)
    if found is None:
        raise CatalogueError(f"property {name} of facet {facet} has no definition")
    return found


def _read(paths: Sequence[Path], columns: list[str]) -> Any:
    return pa.concat_tables([cast("Any", pq).read_table(p, columns=columns) for p in paths])


def _rows_in(paths: Sequence[Path]) -> int:
    return sum(int(cast("Any", pq).read_metadata(p).num_rows) for p in paths)


def _stat(
    subject: str,
    total: int | None,
    *,
    of: str | None = None,
    source: str | None = None,
    filled: int | None = None,
    value: str | None = None,
) -> Row:
    return {
        "stat_id": f"{subject}/{of or ''}/{source or ''}",
        "subject": subject,
        "property": of,
        "source_id": source,
        "total_count": total,
        "filled_count": filled,
        "value": value,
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
        nulls = sum(int(_read([p], [name])[name].null_count) for p in paths)  # a file at a time: text is large
        stats.append(_stat(facet, total, of=name, filled=total - nulls))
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
        out.append(_stat(StatSubject.RECORD, records, source=source))
        out.append(_stat("site", sites.get(source, 0), source=source))
        out.append(_stat("site_member", rows.get(source, 0), source=source))
        for attribute, filled in sorted(_counts(stated, "attribute", "site_key").items()):
            out.append(_stat(StatSubject.RECORD, records, of=attribute, source=source, filled=filled))
    return out


def _drawn_on(facet: str, paths: Sequence[Path], sources: Collection[str]) -> list[Row]:
    """For a facet whose partition is not a source: how many rows draw on each of `sources`, where the rows name it,
    and how many carry each licence, which every row does."""
    names = cast("list[str]", cast("Any", pq).read_schema(paths[0]).names)
    named = next((c for c in ("sources", "source_id", "source") if c in names), None)
    out: list[Row] = []
    if named is not None:
        found: dict[str, int] = {}
        for value in _read(paths, [named])[named].to_pylist():
            for source in set(cast("list[str]", value) if isinstance(value, list) else [value]) - {None}:
                found[source] = found.get(source, 0) + 1
        out = [_stat(facet, n, source=source) for source, n in sorted(found.items()) if source in sources]
    licences: Any = _read(paths, ["licence"])
    for licence, n in sorted(_counts(licences.drop_null(), "licence", "licence").items()):
        out.append({**_stat(facet, n, of="licence", value=licence), "stat_id": f"{facet}/licence//{licence}"})
    return out


def _fetch_stats(paths: Sequence[Path], sources: Sequence[str]) -> list[Row]:
    """What the `run` facet's rows say of each source, as of the newest of them."""
    columns = ["source", "kind", "ended_at", "outcome", "message"]
    rows: list[Row] = _read(paths, columns).to_pylist()
    if not rows:
        return []
    rows.sort(key=lambda r: r["ended_at"])  # stable: of two at one time, the later recorded stands
    newest = rows[-1]["ended_at"]
    out: list[Row] = []
    for source in sources:
        mine = [r for r in rows if r["source"] == source]
        if not mine:
            continue
        asked = [r for r in mine if r["kind"] == RowKind.RUN]
        checks = [r for r in mine if r["kind"] == RowKind.CHECK]
        bad = [r for r in mine if r["outcome"] in (RunStatus.FAILED, RunStatus.HELD)]
        # what a stage after the fetch found wrong stands until it finds it right again
        stands = (
            checks[-1]
            if checks and (not asked or checks[-1]["outcome"] in (RunStatus.FAILED, RunStatus.HELD))
            else asked[-1]
        )
        found: dict[str, str | None] = {"as_of": newest.date().isoformat(), "state": stands["outcome"]}
        if asked:
            found["checked"] = asked[-1]["ended_at"].date().isoformat()
        if updated := [r for r in asked if r["outcome"] == RunStatus.OK]:
            found["updated"] = updated[-1]["ended_at"].date().isoformat()
        if bad:
            found["error"] = bad[-1]["message"]
            found["error_on"] = bad[-1]["ended_at"].date().isoformat()
        out += [_stat(StatSubject.FETCH, None, of=of, source=source, value=value) for of, value in found.items()]
        recent = [r for r in asked if r["ended_at"] >= newest - RECENT]
        good = sum(r["outcome"] in GOOD for r in recent)
        out.append(_stat(StatSubject.FETCH, len(recent), of="recent", source=source, filled=good))
    return out


def _health(rows: Sequence[RunRow], as_of: datetime | None) -> Row:
    """What the run history says of one source; `as_of` is the end of the newest attempt on any. None: not known."""
    runs = [r for r in rows if r.kind == RowKind.RUN]
    checks = [r for r in rows if r.kind == RowKind.CHECK]
    ended = datetime.fromisoformat
    good = [r for r in runs if r.status in GOOD]
    since = [ended(found[0].started_at) for each in (runs, checks)
             if (found := trailing(each)) and found[-1].message != CAPPED]  # fmt: skip
    failed = [r for r in rows if r.status in UNFILLED and r.message != CAPPED]
    last = max(failed, key=lambda r: ended(r.ended_at), default=None)
    error: ErrorClass | None = None
    if last and as_of and (since or ended(last.ended_at) >= as_of - RECENT) and last.error_class in set(ErrorClass):
        error = ErrorClass(last.error_class)
    recent = [r for r in runs if as_of and ended(r.ended_at) >= as_of - RECENT]
    return {
        "last_checked_at": ended(runs[-1].ended_at) if runs else None,
        "last_ok_at": ended(good[-1].ended_at) if good else None,
        "failing_since": min(since, default=None),
        "last_error_class": error.value if error else None,
        "last_error": REASONS[error] if error else None,
        "success_rate_30d": sum(r.status in GOOD for r in recent) / len(recent) if recent else None,
    }


def _kept(row: Row, published: Mapping[str, Any] | None) -> Row:
    """A source's row, with the published values of what moves with every attempt when nothing else about it
    changed: attempts alone make no commit, and these go out with the next change."""
    if published is None:
        return row
    if any(published.get(name) != value for name, value in row.items() if name not in ("source_id", *MOVING)):
        return row
    return {**row, **{name: published.get(name) for name in MOVING}}


def _connectors() -> list[Row]:
    """A row a registered kind, from its class. The contract suite runs the kinds that are fetched as whole tables, and
    `test_source_state.py` holds that this is so."""
    tables = registry.table_kinds()
    out: list[Row] = []
    for kind, cls in registry.registered().items():
        doc = inspect.cleandoc(cls.__doc__ or "").strip()
        if not doc:
            raise CatalogueError(f"connector kind {kind} has no first docstring line")
        reason = registry.unfilled_reason(cls)
        out.append(
            {
                "kind": kind,
                "summary": doc.splitlines()[0].strip(),
                "is_filled": reason is None,
                "not_filled_reason": reason,
                "has_contract_test": kind in tables or registry.is_collection(kind),
                "storage_modes": [mode.value for mode in registry.traits(kind).storage],
                "options_schema": json.dumps(cls.Options.model_json_schema(by_alias=True), sort_keys=True),
            }
        )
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


def _source(info: SourceInfo, entry: Mapping[str, Any]) -> Row:
    """A published source's row. Its strings are checked as written: YAML reads an unquoted `NO` as false."""
    owner = f"source {_named(info.source_id, 'source', check_source_id)}"
    for key in ("title", "publisher", "country"):
        _text(owner, entry, key, is_required=True)
    for key in ("licence", "url", "licence_url", "attribution"):
        _text(owner, entry, key)
    return {
        "source_id": info.source_id,
        "title": info.title,
        "publisher": info.publisher,
        "country": info.country_name,
        "region": info.admin1_name,
        "kind": info.kind,
        "url": info.url if info.url and not has_secret(info.url) else None,
        "cadence": _text(owner, entry, "cadence"),
        "summary": _text(owner, entry, "summary"),
        "caveats": _text(owner, entry, "caveats"),
        "licence_url": info.licence_url if names_licence(info.licence) else None,
        "attribution": info.attribution,
        "storage": storage_of(info.kind, _text(owner, entry, "storage")),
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
    *,
    states: Mapping[str, State],
    history: Sequence[RunRow],
    published: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, pa.Table]:
    """The tables, stamped. `producers` is each facet's, `files` the facet files by dataset path, `infos` every
    catalogue entry, `states` what `status` says of each, and `history` the run history. `published` is the rows of
    `catalog_source` the dataset holds, by id, when no facet of its commit differs from these."""
    catalogue = Catalogue(catalog)
    by_facet: dict[str, list[Path]] = {}
    for path in sorted(files):
        by_facet.setdefault(path.split("/")[1], []).append(files[path])
    partitions: dict[str, dict[str, list[Path]]] = {}  # facet -> partition -> its parts
    for path in sorted(files):
        partitions.setdefault(path.split("/")[1], {}).setdefault(facet_partition(path), []).append(files[path])
    statements = {facet_partition(p): files[p] for p in files if p.split("/")[1] == "statement"}
    facets, properties = definitions(catalog)
    site = _site_attributes(catalog)

    rows: dict[str, list[Row]] = {name: [] for name in TABLES}
    inputs = {path: _content(file) for path, file in files.items()}
    drawn = {facet_partition(p) for p in files} - {ALL}  # whose rows are in these files
    as_of = max((datetime.fromisoformat(r.ended_at) for r in history), default=None)
    attempts: dict[str, list[RunRow]] = {}
    for attempt in history:
        attempts.setdefault(attempt.source, []).append(attempt)
    for source, info in sorted(infos.items()):
        said = states[source]
        row = {
            **_source(info, catalogue.raw_entry(source)),
            "state": said.state,
            "state_reason": said.public_reason,
            **_health(attempts.get(source, []), as_of),
        }
        rows["catalog_source"].append(_kept(row, (published or {}).get(source)))
        inputs[f"catalogue/{source}"] = input_hash({}, plain(rows["catalog_source"][-1]))
        if source not in drawn:
            continue
        plan = catalogue.source(source)
        if plan.mapping_file is not None:
            resources, lines = _mapped(source, plan.mapping)
            rows["catalog_resource"] += resources
            rows["catalog_mapping"] += lines
            inputs[f"mapping/{source}"] = plan.mapping_sha256
    for facet, paths in by_facet.items():
        spec = producers[facet]
        if facet not in facets:
            raise CatalogueError(f"facet {facet} has no definition")
        rows["catalog_facet"].append(
            {
                "facet": facet,
                **facets[facet],
                "built_by": spec.id,
                "built_by_version": spec.version,
                "partitioned_by": PartitionedBy.SOURCE if set(partitions[facet]) != {ALL} else PartitionedBy.ALL,
            }
        )
        columns, stats = _columns(facet, paths)
        for name, kind in columns:
            rows["catalog_property"].append(
                {
                    "property_id": f"{facet}/{name}",
                    "facet": facet,
                    "name": name,
                    "type": kind,
                    **_definition(facet, name, properties, site),
                }
            )
        rows["catalog_stat"] += [_stat(facet, _rows_in(paths)), *stats]
    rows["catalog_stat"] += _source_stats(by_facet, statements)
    # what each source has in a facet partitioned by source; `statement`'s is counted with the records above
    rows["catalog_stat"] += [
        _stat(facet, _rows_in(paths), source=partition)
        for facet, found in partitions.items()
        if facet != "statement"
        for partition, paths in found.items()
        if partition != ALL
    ]
    for facet, found in partitions.items():  # the rows of the sites and their members are counted with the records
        if facet not in ("statement", "site", "site_member") and set(found) == {ALL}:
            rows["catalog_stat"] += _drawn_on(facet, found[ALL], drawn)
    if "run" in by_facet:
        rows["catalog_stat"] += _fetch_stats(by_facet["run"], sorted(infos))

    rows["catalog_connector"] = _connectors()
    authored = {name: rows[f"catalog_{name}"] for name in ("facet", "property", "connector")}
    read = input_hash(inputs, {f"{name}s": found for name, found in authored.items()})
    return {o.name: _stamped(o, rows[o.name], infos, read) for o in CATALOG.outputs}


def catalog_bytes(table: pa.Table) -> bytes:
    meta = {k.decode(): v.decode() for k, v in (table.schema.metadata or {}).items()}
    return parquet_bytes(table, meta, row_group_size=ROW_GROUP)
