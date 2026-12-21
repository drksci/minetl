"""Harmonise a layer source's rows (workings, places, survey rows) through a format-2 mapping, and link them.

Generic: nothing here names a jurisdiction, a publisher or a source. A mapping file (`catalog/mappings/<stem>.yaml`,
`tables:` with a row kind and a rule for each column, `templates:` that tables share) says what each column means; this
module interprets the part of the grammar that describes *features*:

* `row: {kind: working | place | statements, namespace, key, constants}`; `use: <template>` shares columns;
* a column's `key: native_id | subject`, `exclude`, `map: <target>` (or a list of targets) with `crosswalk`, `term`
  (`by_name`, `source_coded`), `period` (a year), `name`, `geometry`, and `relate: {kind, namespace, key, relation,
  link_rule, link_level, null_values, split}`.

Output, deterministic (no clock, sorted columns, rows in layer then object-id order):

* `features`: one row for each source row. Every mapped column gives `<target>` (the term code where a crosswalk or
  vocabulary has one, else the publisher's text) and, for a term, `<target>_raw` (the publisher's word) and
  `<target>_match` (how the crosswalk matched). A value is never replaced by a computed one. The source's own geometry
  columns pass through unchanged.
* `links`: one row for each relation a row states (`relate`, and the join of a `statements` table to its subject), with
  the method (`key`: the publisher's own identifier), the `link_level` the mapping declares, and the outcome of
  looking the target up: `resolved`, `dangling` (the key names nothing we hold), `ambiguous` (it names several) or
  `unchecked` (a kind of target nothing is held for). A relation whose value is null or in `null_values` is no link.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow ships partial types)
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc

from minetl.core.keys import int_text
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.harmonise import Tracker, _term, as_text, as_year, clean  # pyright: ignore[reportPrivateUsage]

Spec = dict[str, Any]
LINK_METHODS = {"ref": "key"}  # the mapping's `link_rule` to the method recorded: a publisher's own identifier
GEOMETRY_COLUMNS = ("geometry_wkb",)
LEAD = ("feature_uid", "source_id", "source_table", "source_row", "native_id", "row_kind", "namespace", "subject_key")
LINK_SCHEMA = pa.schema(
    [
        ("feature_uid", pa.string()),
        ("source_id", pa.string()),
        ("source_table", pa.string()),
        ("source_row", pa.int64()),
        ("relation", pa.string()),
        ("target_kind", pa.string()),
        ("target_namespace", pa.string()),
        ("target_key", pa.string()),
        ("link_method", pa.string()),
        ("link_level", pa.string()),
        ("confidence", pa.float64()),
        ("status", pa.string()),
    ]
)


class TargetIndex:
    """What a link's target can be looked up in: the keys held for each (kind, namespace). Built by the caller."""

    def __init__(self) -> None:
        self._keys: dict[tuple[str, str], dict[str, int]] = {}

    def add(self, kind: str, namespace: str, keys: Sequence[str | None]) -> None:
        held = self._keys.setdefault((kind, namespace), {})
        for key in keys:
            if key is not None:
                held[key] = held.get(key, 0) + 1

    def holds(self, kind: str, namespace: str) -> bool:
        return (kind, namespace) in self._keys

    def count(self, kind: str, namespace: str, key: str) -> int:
        return self._keys.get((kind, namespace), {}).get(key, 0)


@dataclass
class FeatureResult:
    features: pa.Table
    links: pa.Table
    rows: Counter[str] = field(default_factory=lambda: Counter())  # source table -> rows
    drift: Counter[str] = field(default_factory=lambda: Counter())  # "<crosswalk>: <word>" -> rows it does not cover
    unlinked: Counter[str] = field(
        default_factory=lambda: Counter()
    )  # relation -> rows whose value is null or excluded


def table_spec(mapping: Spec, name: str) -> Spec:
    """The mapping's table `name` with its `use:` template's row and columns folded in (the table's own win)."""
    tables = cast("dict[str, Spec]", mapping.get("tables") or {})
    spec = dict(tables[name])
    template = cast("dict[str, Spec]", mapping.get("templates") or {}).get(cast("str", spec.get("use", "")))
    if template:
        spec.setdefault("row", template["row"])
        spec["columns"] = {**cast("Spec", template.get("columns") or {}), **cast("Spec", spec.get("columns") or {})}
    return spec


def _targets(spec: Spec) -> list[str]:
    target = spec.get("map")
    return [target] if isinstance(target, str) else list(cast("list[str]", target or []))


def _fill(template: str, row: Mapping[str, Any]) -> str | None:
    values = {c: as_text(row.get(c)) for c in re.findall(r"\{(\w+)\}", template)}
    if any(v is None for v in values.values()):
        return None
    return re.sub(r"\{(\w+)\}", lambda m: cast("str", values[m.group(1)]), template)


def _join(mapping: Spec, join: str) -> Spec:
    found = [j for j in cast("list[Spec]", mapping.get("joins") or []) if j.get("id") == join]
    if not found:
        raise KeyError(f"the mapping has no join {join!r}")
    return found[0]


def harmonise_features(
    mapping: Spec,
    source_id: str,
    layers: Mapping[str, pa.Table],
    vocabs: Vocabularies,
) -> FeatureResult:
    """`layers` maps a mapping table name to the source table that holds its rows."""
    defaults = cast("Spec", mapping.get("defaults") or {})
    crosswalks = cast("dict[str, str]", mapping.get("crosswalks") or {})  # a local name to a crosswalk's file stem
    zero_is_null = set(cast("list[str]", defaults.get("zero_is_null") or []))
    tracker = Tracker()
    namespace_of = {
        t: cast("str", n)
        for t in cast("dict[str, Spec]", mapping.get("tables") or {})
        if (n := cast("Spec", table_spec(mapping, t).get("row") or {}).get("namespace"))
    }
    out: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    result = FeatureResult(pa.table({}), pa.table({}))

    for name in sorted(layers):
        spec = table_spec(mapping, name)
        row_spec = cast("Spec", spec["row"])
        kind = cast("str", row_spec["kind"])
        namespace = cast("str", row_spec.get("namespace") or source_id)
        columns = cast("dict[str, Spec]", spec.get("columns") or {})
        table = layers[name]
        rows: list[dict[str, Any]] = table.to_pylist()
        geometry_present = [c for c in GEOMETRY_COLUMNS if c in table.column_names]
        oid = _object_id(table, columns)
        result.rows[name] += len(rows)
        represents = next(
            (c.get("represents") for c in columns.values() if c.get("geometry")),
            None,
        )
        for row in rows:
            native = next(
                (as_text(row.get(c)) for c, s in columns.items() if s.get("key") == "native_id"),
                None,
            )
            subject = next((as_text(row.get(c)) for c, s in columns.items() if s.get("key") == "subject"), None)
            if native is None and row_spec.get("key"):
                native = as_text(row.get(cast("list[str]", row_spec["key"])[0]))
            row_id = oid(row)
            uid = f"{namespace}:{native}" if native is not None else f"{source_id}:{name}:{row_id}"
            record: dict[str, Any] = {
                "feature_uid": uid,
                "source_id": source_id,
                "source_table": name,
                "source_row": row_id,
                "native_id": native,
                "row_kind": kind,
                "namespace": namespace,
                "subject_key": subject,
                "place_kind": row_spec.get("place_kind"),
                "geometry_represents": represents,
                **{c: row.get(c) for c in geometry_present},
                **{k: as_text(v) for k, v in cast("Spec", row_spec.get("constants") or {}).items()},
            }
            for column, cspec in columns.items():
                value = clean(row.get(column))
                if column in zero_is_null and value in (0, 0.0):
                    value = None
                _column(record, column, cspec, value, vocabs, tracker, crosswalks)
                if "relate" in cspec:
                    _relate(links, result, record, row, column, cast("Spec", cspec["relate"]), value)
            if kind == "statements":
                _subject_link(links, record, row_spec, mapping, namespace_of)
            out.append(record)

    result.drift = Counter(
        {f"{where}: {word}": n for where, words in tracker.drift.items() for word, n in words.items()}
    )
    result.features = _features_table(out)
    result.links = pa.Table.from_pylist(links, schema=LINK_SCHEMA)
    return result


def _object_id(table: pa.Table, columns: Mapping[str, Spec]) -> Any:
    named = next(
        (c for c, s in columns.items() if cast("Spec", s.get("exclude") or {}).get("reason") == "system_id"), None
    )
    column = named if named in table.column_names else "objectid"
    return lambda row: row.get(column)


def _column(
    record: dict[str, Any],
    column: str,
    spec: Spec,
    value: object,
    vocabs: Vocabularies,
    tracker: Tracker,
    crosswalks: Mapping[str, str],
) -> None:
    targets = _targets(spec)
    if not targets or spec.get("geometry"):
        return
    first, rest = targets[0], targets[1:]
    term = cast("Spec", spec.get("term") or {})
    if (stem := spec.get("crosswalk")) is not None:
        match, raw = _term(vocabs, tracker, crosswalks.get(cast("str", stem), cast("str", stem)), None, value)
        record[first] = match.code if match else None
        record[f"{first}_raw"] = raw
        record[f"{first}_match"] = match.predicate if match else ("unmapped" if raw is not None else None)
    elif spec.get("period") is not None:
        record[first] = as_year(value)
    elif (vocab := term.get("by_name")) is not None:
        text = as_text(value)
        record[first] = vocabs.get(cast("str", vocab)).by_name(text) if text else None
        record[f"{first}_raw"] = text
    else:
        record[first] = as_text(value)
    for target in rest:  # a second meaning of the same publisher word is kept as its own column
        record[target] = as_text(value)


def _relate(
    links: list[dict[str, Any]],
    result: FeatureResult,
    record: dict[str, Any],
    row: Mapping[str, Any],
    column: str,
    rel: Spec,
    value: object,
) -> None:
    """`value` is the cell after the mapping's nulls (`null_values`, `zero_is_null`)."""
    relation = cast("str", rel["relation"])
    if value is None or value in cast("list[Any]", rel.get("null_values") or []):
        result.unlinked[relation] += 1
        return
    key = _fill(cast("str", rel.get("key") or "{" + column + "}"), row)
    if key is None:
        result.unlinked[relation] += 1
        return
    target_kind = cast("str", rel["kind"])
    namespace = cast("str", rel.get("namespace") or "")
    parts = re.split(cast("str", rel["split"]), key) if rel.get("split") else [key]
    for part in (p.strip() for p in parts):
        if not part:
            continue
        links.append(
            _link(
                record,
                relation,
                target_kind,
                namespace,
                int_text(part) if target_kind in ("site", "place") else part,
                rel,
            )
        )


def _link(
    record: Mapping[str, Any],
    relation: str,
    kind: str,
    namespace: str,
    key: str | None,
    rel: Spec,
) -> dict[str, Any]:
    return {
        "feature_uid": record["feature_uid"],
        "source_id": record["source_id"],
        "source_table": record["source_table"],
        "source_row": record["source_row"],
        "relation": relation,
        "target_kind": kind,
        "target_namespace": namespace,
        "target_key": key,
        "link_method": {"ref": "key"}.get(
            cast("str", rel.get("link_rule") or "ref"), cast("str", rel.get("link_rule"))
        ),
        "link_level": rel.get("link_level"),
        "confidence": 1.0,
        "status": "unchecked",  # `resolve_links` looks the target up
    }


def _subject_link(
    links: list[dict[str, Any]],
    record: Mapping[str, Any],
    row_spec: Spec,
    mapping: Spec,
    namespace_of: Mapping[str, str],
) -> None:
    """A `statements` row says something about another row: its join names the subject's table and column."""
    subject = cast("Spec", row_spec["subject"])
    join = _join(mapping, cast("str", subject["join"]))
    target = cast("Spec", join["to"])
    namespace = namespace_of.get(cast("str", target["table"]), "")
    key = record["subject_key"]
    links.append(
        _link(
            record,
            "statements_subject",
            cast("str", subject["kind"]),
            f"{namespace}.{cast('list[str]', target['cols'])[0]}",
            key,
            {"link_rule": "ref", "link_level": subject.get("link_level")},
        )
    )


def _features_table(rows: list[dict[str, Any]]) -> pa.Table:
    names = sorted({k for r in rows for k in r} - set(LEAD)) if rows else []
    order = [*LEAD, *names]
    arrays: list[pa.Array] = []
    for column in order:
        values: list[object] = [r.get(column) for r in rows]
        arrays.append(pa.array(values, type=_type(column, values)))
    return pa.Table.from_arrays(arrays, names=order)


def _type(column: str, values: list[object]) -> pa.DataType:
    if column == "geometry_wkb":
        return pa.binary()
    if column == "source_row":
        return pa.int64()
    return pa.string()


def join_index(mapping: Spec, features: pa.Table, index: TargetIndex) -> None:
    """Hold, for each join of the mapping whose far side is among `features`, the values of its column: what a
    `statements` row's subject key is looked up in. The far column is read as the feature column it maps to."""
    for join in cast("list[Spec]", mapping.get("joins") or []):
        target = cast("Spec", join.get("to") or {})
        name = target.get("table")
        if not isinstance(name, str) or name not in cast("dict[str, Any]", mapping.get("tables") or {}):
            continue
        spec = table_spec(mapping, name)
        namespace = cast("Spec", spec["row"]).get("namespace")
        column = cast("list[str]", target.get("cols") or [""])[0]
        mapped = _targets(cast("Spec", cast("Spec", spec.get("columns") or {}).get(column) or {}))
        if not namespace or not mapped or mapped[0] not in features.column_names:
            continue
        if index.holds("working", f"{namespace}.{column}"):
            continue  # another join already named this column
        here = features.filter(pc.field("source_table") == name)
        index.add("working", f"{namespace}.{column}", here[mapped[0]].to_pylist())


def resolve_links(links: pa.Table, index: TargetIndex) -> pa.Table:
    """The links with `status` set from what `index` holds; a kind nothing is held for stays `unchecked`."""
    rows: list[dict[str, Any]] = links.to_pylist()
    for row in rows:
        kind, namespace, key = row["target_kind"], row["target_namespace"], row["target_key"]
        if key is None or not index.holds(kind, namespace):
            row["status"] = "unchecked"
            continue
        n = index.count(kind, namespace, key)
        row["status"] = "resolved" if n == 1 else "dangling" if n == 0 else "ambiguous"
    return pa.Table.from_pylist(rows, schema=LINK_SCHEMA)
