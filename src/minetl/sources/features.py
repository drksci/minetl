"""The feature half of the mapping interpreter: rows of workings, places and survey rows, and the links they state.

Generic: nothing here names a jurisdiction, a publisher or a source. `sources/harmonise.py` hands this module the tables
whose rows are features (`row: {kind: working | place}`, and `statements` about a working); the grammar it reads:

* `row: {kind: working | place | statements, namespace, key, constants, nearest_site}`; `use: <template>` shares
  columns;
* a column's `key: native_id | subject`, `exclude`, `map: <target>` (or a list of targets) with `crosswalk`, `term`
  (`by_name`, `source_coded`), `period` (a year), `name`, `geometry`, `null_values`, and `relate: {kind, namespace, key,
  relation, link_rule, link_level, null_values, split, when}`. A column may carry a list of such specs.
* `nearest_site: {within_m, namespaces, confidence}` on the row: a feature that no key links to a site is linked to the
  nearest site within `within_m` (of a site whose record is in one of `namespaces`, when given). The rule is the
  catalogue's; the link records its method and distance, so it is never mistaken for a key.

Output, deterministic (no clock, sorted columns, rows in layer then row order):

* `features`: one row for each source row. Every mapped column gives `<target>` (the term code where a crosswalk or
  vocabulary has one, else the publisher's text) and, for a term, `<target>_raw` (the publisher's word) and
  `<target>_match` (how the crosswalk matched). A value is never replaced by a computed one. The source's own geometry
  columns pass through unchanged.
* `links`: one row for each relation a row states (`relate`, and the join of a `statements` table to its subject), with
  the method (`key`: the publisher's own identifier; `nearest`: position), the `link_level` the mapping declares, and
  the outcome of looking the target up (`resolve_links`): `resolved`, `dangling` (the key names nothing we hold),
  `ambiguous` (it names several) or `unchecked` (a kind of target nothing is held for). A relation whose value is null
  or in `null_values` is no link.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow and shapely ship partial types)
import math
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc
import shapely

from minetl.core.keys import int_text
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.values import Tracker, as_text, as_year, clean, is_null, term

Spec = dict[str, Any]
GEOMETRY_COLUMNS = ("geometry_wkb",)
LEAD = ("feature_uid", "source_id", "source_table", "source_row", "native_id", "row_kind", "namespace", "subject_key")
NEAREST = "nearest"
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
        ("target_id", pa.string()),  # the registry's site id, once resolved
        ("link_method", pa.string()),
        ("link_level", pa.string()),
        ("confidence", pa.float64()),
        ("distance_m", pa.float64()),  # a `nearest` link: how far the feature is from the site's position
        ("status", pa.string()),
    ]
)
_M_PER_DEGREE = 111_320.0


class TargetIndex:
    """What a link's target can be looked up in: the keys held for each (kind, namespace), and for a site the registry
    id each key belongs to. Built by the caller."""

    def __init__(self) -> None:
        self._keys: dict[tuple[str, str], dict[str, int]] = {}
        self._ids: dict[tuple[str, str, str], str] = {}

    def add(self, kind: str, namespace: str, keys: Sequence[str | None], ids: Sequence[str] | None = None) -> None:
        held = self._keys.setdefault((kind, namespace), {})
        for i, key in enumerate(keys):
            if key is not None:
                held[key] = held.get(key, 0) + 1
                if ids is not None:
                    self._ids[(kind, namespace, key)] = ids[i]

    def holds(self, kind: str, namespace: str) -> bool:
        return (kind, namespace) in self._keys

    def count(self, kind: str, namespace: str, key: str) -> int:
        return self._keys.get((kind, namespace), {}).get(key, 0)

    def id_of(self, kind: str, namespace: str, key: str) -> str | None:
        return self._ids.get((kind, namespace, key))


@dataclass(frozen=True)
class SitePoint:
    site_id: str
    lon: float
    lat: float
    namespace: str


class SiteGrid:
    """Sites by position, for `nearest_site`: a grid of cells about a kilometre across."""

    CELL = 0.01  # degrees

    def __init__(self, points: Sequence[SitePoint]) -> None:
        self._cells: dict[tuple[int, int], list[SitePoint]] = defaultdict(list)
        for p in points:
            self._cells[(math.floor(p.lon / self.CELL), math.floor(p.lat / self.CELL))].append(p)

    def nearest(
        self, lon: float, lat: float, within_m: float, namespaces: frozenset[str] | None
    ) -> tuple[SitePoint, float] | None:
        reach = math.ceil(within_m / (_M_PER_DEGREE * self.CELL * max(math.cos(math.radians(lat)), 0.2))) + 1
        ci, cj = math.floor(lon / self.CELL), math.floor(lat / self.CELL)
        best: tuple[float, str, SitePoint] | None = None
        for di in range(-reach, reach + 1):
            for dj in range(-reach, reach + 1):
                for p in self._cells.get((ci + di, cj + dj), ()):
                    if namespaces is not None and p.namespace not in namespaces:
                        continue
                    d = metres_apart(lon, lat, p.lon, p.lat)
                    if d <= within_m and (best is None or (d, p.site_id) < (best[0], best[1])):
                        best = (d, p.site_id, p)
        return None if best is None else (best[2], best[0])


def metres_apart(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    dlat = (lat1 - lat2) * _M_PER_DEGREE
    dlon = (lon1 - lon2) * _M_PER_DEGREE * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dlat, dlon)


@dataclass
class FeatureResult:
    features: pa.Table
    links: pa.Table
    rows: Counter[str] = field(default_factory=lambda: Counter())  # source table -> rows
    drift: dict[str, Counter[str]] = field(default_factory=lambda: {})  # crosswalk -> publisher word -> rows
    unlinked: Counter[str] = field(
        default_factory=lambda: Counter()
    )  # relation -> rows whose value is null or excluded
    columns: dict[str, dict[str, str]] = field(default_factory=lambda: {})  # table -> column -> disposition
    nearest: dict[str, Spec] = field(default_factory=lambda: {})  # table -> its `nearest_site` rule


def table_spec(mapping: Spec, name: str) -> Spec:
    """The mapping's table `name` with its `use:` template's row and columns folded in (the table's own win)."""
    tables = cast("dict[str, Spec]", mapping.get("tables") or {})
    spec = dict(tables[name])
    template = cast("dict[str, Spec]", mapping.get("templates") or {}).get(cast("str", spec.get("use", "")))
    if template:
        spec.setdefault("row", template["row"])
        spec["columns"] = {**cast("Spec", template.get("columns") or {}), **cast("Spec", spec.get("columns") or {})}
    return spec


def _specs(line: Any) -> list[Spec]:
    if isinstance(line, list):
        return [cast("Spec", x) for x in cast("list[Any]", line) if isinstance(x, dict)]
    return [cast("Spec", line)] if isinstance(line, dict) else []


def _geometry(line: Any) -> bool:
    return any(s.get("geometry") for s in _specs(line))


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


def _read(table: pa.Table, columns: Mapping[str, Any], oid: str | None) -> list[dict[str, Any]]:
    """Only the columns the mapping reads (a layer of a quarter of a million rows has dozens it does not)."""
    wanted = set(columns) | set(GEOMETRY_COLUMNS) | ({oid} if oid else set())
    for line in columns.values():
        for s in _specs(line):
            rel = cast("Spec", s.get("relate") or {})
            wanted |= set(cast("Spec", rel.get("when") or {}))
            wanted |= set(re.findall(r"\{(\w+)\}", str(rel.get("key") or "")))
    return table.select([c for c in table.column_names if c in wanted]).to_pylist()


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
        columns = cast("dict[str, Any]", spec.get("columns") or {})
        table = layers[name]
        oid = _object_id(table, columns)
        rows = _read(table, columns, oid)
        geometry_present = [c for c in GEOMETRY_COLUMNS if c in table.column_names]
        result.rows[name] += len(rows)
        present = set(table.column_names)
        result.columns[name] = {
            # the connector writes every layer's geometry as `geometry_wkb`, whatever the publisher calls it
            c: "harmonised" if c in present or (_geometry(line) and GEOMETRY_COLUMNS[0] in present) else "absent"
            for c, line in columns.items()
        } | {c: "unlisted" for c in present if c not in columns and c not in GEOMETRY_COLUMNS}
        if row_spec.get("nearest_site"):
            result.nearest[name] = cast("Spec", row_spec["nearest_site"])
        represents = next(
            (s.get("represents") for line in columns.values() for s in _specs(line) if s.get("geometry")), None
        )
        native_col = next((c for c, line in columns.items() for s in _specs(line) if s.get("key") == "native_id"), None)
        subject_col = next((c for c, line in columns.items() for s in _specs(line) if s.get("key") == "subject"), None)
        for i, row in enumerate(rows):
            native = as_text(row.get(native_col)) if native_col else None
            subject = as_text(row.get(subject_col)) if subject_col else None
            if native is None and row_spec.get("key"):
                native = as_text(row.get(cast("list[str]", row_spec["key"])[0]))
            numbered = row.get(oid) if oid else None
            row_id = numbered if isinstance(numbered, int) else i  # a text row id ("shaft.12") is not a row number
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
            for column, line in columns.items():
                for cspec in _specs(line):
                    value = clean(row.get(column))
                    if column in zero_is_null and value in (0, 0.0):
                        value = None
                    if value is not None and is_null(value, cast("list[Any]", cspec.get("null_values") or [])):
                        value = None
                    _column(record, column, cspec, value, vocabs, tracker, crosswalks)
                    if "relate" in cspec:
                        _relate(links, result, record, row, column, cast("Spec", cspec["relate"]), value)
            if kind == "statements":
                _subject_link(links, record, row_spec, mapping, namespace_of)
            out.append(record)

    result.drift = tracker.drift
    result.features = _features_table(out)
    result.links = pa.Table.from_pylist(links, schema=LINK_SCHEMA)
    return result


def _object_id(table: pa.Table, columns: Mapping[str, Any]) -> str | None:
    """The column that numbers the rows (`exclude: {reason: system_id}`, else `objectid`); None: the row order does."""
    named = next(
        (
            c
            for c, line in columns.items()
            for s in _specs(line)
            if cast("Spec", s.get("exclude") or {}).get("reason") == "system_id"
        ),
        None,
    )
    column = named if named in table.column_names else "objectid"
    return column if column in table.column_names else None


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
    spec_term = cast("Spec", spec.get("term") or {})
    if (stem := spec.get("crosswalk")) is not None:
        match, raw = term(vocabs, tracker, crosswalks.get(cast("str", stem), cast("str", stem)), None, value)
        record[first] = match.code if match else None
        record[f"{first}_raw"] = raw
        record[f"{first}_match"] = match.predicate if match else ("unmapped" if raw is not None else None)
    elif spec.get("period") is not None:
        record[first] = as_year(value)
    elif (vocab := spec_term.get("by_name")) is not None:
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
    when = cast("Spec", rel.get("when") or {})
    if any(as_text(row.get(c)) != str(v) for c, v in when.items()):
        return  # the relation is stated only by rows of the kind `when` names
    if value is None or value in cast("list[Any]", rel.get("null_values") or []):
        result.unlinked[relation] += 1
        return
    key = _fill(cast("str", rel.get("key") or "{" + column + "}"), row)
    if key is None:
        result.unlinked[relation] += 1
        return
    target_kind = cast("str", rel["kind"])
    namespace = cast("str", rel.get("namespace") or "")
    pieces = re.split(cast("str", rel["split"]), key) if rel.get("split") else [key]
    for part in (p.strip() for p in pieces):
        if not part:
            continue
        links.append(
            _link(
                record,
                relation,
                target_kind,
                namespace,
                int_text(part) if target_kind in ("site", "place", "working") else part,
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
        "target_id": None,
        "link_method": {"ref": "key"}.get(
            cast("str", rel.get("link_rule") or "ref"), cast("str", rel.get("link_rule"))
        ),
        "link_level": rel.get("link_level"),
        "confidence": 1.0,
        "distance_m": None,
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
        arrays.append(pa.array(values, type=_type(column)))
    return pa.Table.from_arrays(arrays, names=order)


def _type(column: str) -> pa.DataType:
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
        mapped = _targets(next(iter(_specs(cast("Spec", spec.get("columns") or {}).get(column))), {}))
        if not namespace or not mapped or mapped[0] not in features.column_names:
            continue
        if index.holds("working", f"{namespace}.{column}"):
            continue  # another join already named this column
        here = features.filter(pc.field("source_table") == name)
        index.add("working", f"{namespace}.{column}", here[mapped[0]].to_pylist())


def feature_point(wkb: object) -> tuple[float, float] | None:
    if not isinstance(wkb, bytes | bytearray | memoryview):
        return None
    geom = cast("Any", shapely.from_wkb(bytes(wkb)))
    if geom is None or geom.is_empty:
        return None
    p = geom if geom.geom_type == "Point" else geom.point_on_surface()
    return float(p.x), float(p.y)


def resolve_links(
    links: pa.Table,
    index: TargetIndex,
    *,
    features: pa.Table | None = None,
    nearest: Mapping[str, Spec] | None = None,
    sites: SiteGrid | None = None,
) -> pa.Table:
    """The links with `status` (and for a site its registry id) set from what `index` holds; a kind nothing is held for
    stays `unchecked`. Then, for each feature of a table with a `nearest_site` rule that no key resolved to a site, a
    `nearest` link to the closest site within the rule's distance, or none."""
    rows: list[dict[str, Any]] = links.to_pylist()
    linked: set[str] = set()
    for row in rows:
        kind, namespace, key = row["target_kind"], row["target_namespace"], row["target_key"]
        if key is None or not index.holds(kind, namespace):
            row["status"] = "unchecked"
            continue
        n = index.count(kind, namespace, key)
        row["status"] = "resolved" if n == 1 else "dangling" if n == 0 else "ambiguous"
        if n == 1 and kind == "site":
            row["target_id"] = index.id_of(kind, namespace, key)
            linked.add(str(row["feature_uid"]))
    if features is not None and nearest and sites is not None and features.num_rows:
        rows += _nearest(features, nearest, sites, linked)
    return pa.Table.from_pylist(rows, schema=LINK_SCHEMA)


def _nearest(
    features: pa.Table, nearest: Mapping[str, Spec], sites: SiteGrid, linked: set[str]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cols = ["feature_uid", "source_id", "source_table", "source_row", "geometry_wkb"]
    if "geometry_wkb" not in features.column_names:
        return out
    for f in features.select(cols).to_pylist():
        rule = nearest.get(str(f["source_table"]))
        if rule is None or f["feature_uid"] in linked:
            continue
        point = feature_point(f["geometry_wkb"])
        if point is None:
            continue
        spaces = rule.get("namespaces")
        found = sites.nearest(
            point[0], point[1], float(rule["within_m"]), frozenset(cast("list[str]", spaces)) if spaces else None
        )
        if found is None:
            continue
        site, distance = found
        out.append(
            {
                "feature_uid": f["feature_uid"],
                "source_id": f["source_id"],
                "source_table": f["source_table"],
                "source_row": f["source_row"],
                "relation": str(rule.get("relation") or "site_working"),
                "target_kind": "site",
                "target_namespace": site.namespace,
                "target_key": None,
                "target_id": site.site_id,
                "link_method": NEAREST,
                "link_level": str(rule.get("link_level") or "site"),
                "confidence": float(rule.get("confidence", 0.6)),
                "distance_m": round(distance, 1),
                "status": "resolved",
            }
        )
    return out
