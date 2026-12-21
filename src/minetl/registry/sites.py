"""The registry: which records are one site, and one view of each site with every value's source (HARMONISE.md).

Input is the statement tables of every harmonised source (`sources/statements.py`) and, for each source, what its
catalogue entry and mapping say about identity (`RegisterSource`). A statement's subject is `(namespace, key)`.

**Identity**, in this order; every step is recorded in `members` with its basis, and nothing is joined silently:

1. *One key, one record*: rows of any source that name the same subject (a mapping's namespace and key) are one record
   (the two MINOCC distributions both list `au_qld_minocc:<n>`; a deposit a publisher lists twice is one record).
2. *Declared keys*: a `same_as` statement (`relate: {kind: site, relation: same_as}`) joins two subjects that the
   publishers key alike (NSW's mine and its mineral occurrence share a number; GA's three layers share one).
3. *Position and name* (`identity.match` in the catalogue, for a source that compiles or supplements others): a
   cluster whose records all come from such sources joins at most one cluster that holds a register's record, the
   nearest whose normalised name is the same within `within_m`, or failing that one within `copied_within_m` whatever
   its name (a copied position). It never joins two clusters, so it can never bridge them, and the targets are fixed
   before any join, so the order of the work does not matter.

A cluster with a listed record is a **site**. Its anchor is the record of the best-ranked source (catalogue `priority`,
then source id and key) among the records of sources without a `match` rule, so a supplementary or compiled source never
moves an anchor; the registry id is minted from the anchor (`core.keys.site_id`), as AMA minted it.

**View** (`sites`): for each single-valued attribute the value that outranks the others (lower priority, then higher
confidence, then statement id), with its source, confidence and statement. The ranking exists only here (D163).
**Conflicts**: every (site, attribute) whose statements disagree, all values kept. **Aliases**: `native` (another record
of the site), `future` (the record an outranking source of the same namespace would give it), `retired` (an id that left
the registry and the id that replaced it, carried forward every edition).
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow ships partial types)
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import pyarrow as pa

from minetl.core.arrow import where_equal, where_in
from minetl.core.keys import site_id

# attribute -> how to read a statement's value: the column that carries it
SCALAR_ATTRIBUTES: dict[str, str] = {
    "name": "v_text",
    "status": "v_term_code",
    "status_raw": "v_text",
    "site_kind": "v_term_code",
    "position": "position",
    "size_class": "v_term_code",
    "exploration_status": "v_term_code",
    "primary_commodity_code": "v_term_code",
    "record_updated": "v_start",
    "depth_m": "v_num",
    "length_m": "v_num",
    "width_m": "v_num",
    "description": "v_text",
    "locality": "v_text",
    "work_extent": "v_text",
}
POSITION_TOLERANCE_M = 10.0  # two positions closer than this agree (the mapping measured agreement "within 10 m")
_M_PER_DEGREE = 111_320.0
MATCH_RULE_VERSION = 1
_CELL = 0.02  # degrees: the grid the position rule looks candidates up in

# words that do not tell one site from another, dropped before names are compared; a name that is only these is none
_NOISE = frozenset(
    {"the", "mine", "mines", "prospect", "prospects", "deposit", "deposits", "working", "workings"}
    | {"quarry", "quarries", "pit", "pits", "shaft", "shafts", "no"}
)
_ALIKE = {"mount": "mt", "saint": "st", "creek": "ck"}
_NO_NAME = frozenset({"unnamed", "unknown", "no name", "noname", "un named", "name unknown", "unnamed pit"})


@dataclass(frozen=True)
class MatchRule:
    """`identity.match` of a catalogue entry: how its records find the register record they are another record of."""

    within_m: float  # same normalised name within this distance
    copied_within_m: float = 0.0  # any name within this distance: the position was copied (0: never)


@dataclass(frozen=True)
class RegisterSource:
    """One source as the registry sees it: its rank, the tables that list its records and their namespaces."""

    source_id: str
    priority: int  # lower outranks (the catalogue's `priority`)
    tables: tuple[str, ...]  # the mapping's `row: {kind: site}` tables
    namespaces: tuple[str, ...] = ()  # the namespaces those tables list records in
    match: MatchRule | None = None  # a compiled or supplementary source: attaches to a register's site, never bridges


@dataclass
class Registry:
    sites: pa.Table
    conflicts: pa.Table
    aliases: pa.Table
    members: pa.Table
    summary: dict[str, Any] = field(default_factory=lambda: {})
    retired_unaliased: list[str] = field(default_factory=lambda: [])


CONFLICT_SCHEMA = pa.schema(
    [
        ("site_id", pa.string()),
        ("site_key", pa.string()),
        ("attribute", pa.string()),
        ("n_values", pa.int32()),
        ("values", pa.list_(pa.string())),
        ("sources", pa.list_(pa.string())),
        ("statement_ids", pa.list_(pa.string())),
        ("cross_source", pa.bool_()),  # the values come from more than one source
    ]
)
ALIAS_SCHEMA = pa.schema(
    [
        ("alias_id", pa.string()),
        ("site_id", pa.string()),
        ("alias_kind", pa.string()),  # native | future | retired
        ("source_id", pa.string()),
        ("reason", pa.string()),
    ]
)
MEMBER_SCHEMA = pa.schema(
    [
        ("site_id", pa.string()),
        ("member_uid", pa.string()),  # `<namespace>:<key>`, the subject statements name
        ("namespace", pa.string()),
        ("key", pa.string()),
        ("source_id", pa.string()),  # the source that lists the record; null for a key only stated by `same_as`
        ("record_uid", pa.string()),  # `<source_id>:<key>`, the record's own id (the anchor's mints the site id)
        ("anchor", pa.bool_()),
        ("basis", pa.string()),  # anchor | key | same_as | position_name | position
        ("linked_to", pa.string()),  # the member_uid it was joined to
        ("distance_m", pa.float64()),  # position rules: how far apart the two records are
        ("evidence", pa.string()),  # what agreed: the statement id of a `same_as`, or the normalised name
        ("rule_version", pa.int32()),
    ]
)


def name_key(text: object) -> str | None:
    """A name in the form two publishers' spellings of it agree in; None when it names nothing."""
    if text is None:
        return None
    folded = " ".join(re.sub(r"[^a-z0-9]+", " ", str(text).casefold().replace("&", " and ")).split())
    if not folded or folded in _NO_NAME:
        return None
    words = [_ALIKE.get(w, w) for w in folded.split() if w not in _NOISE]
    return " ".join(words) or None


def _metres(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    dlat = (lat1 - lat2) * _M_PER_DEGREE
    dlon = (lon1 - lon2) * _M_PER_DEGREE * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dlat, dlon)


def _norm(attribute: str, st: dict[str, Any]) -> str | None:
    """The value of a statement in a form two sources can be compared in; None when it carries none."""
    how = SCALAR_ATTRIBUTES[attribute]
    if how == "position":
        if st["v_lat"] is None or st["v_lon"] is None:
            return None
        return f"{st['v_lat']:.6f}/{st['v_lon']:.6f}"
    value = st[how]
    if value is None:
        return None
    if how == "v_num":
        return f"{float(value):.6g}"
    if how == "v_text":
        return " ".join(str(value).casefold().split())
    return str(value)


def _distinct(attribute: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One representative statement per value that really differs: positions within the tolerance are one value."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for s in candidates:
        if SCALAR_ATTRIBUTES[attribute] == "position":
            if all(_metres(s["v_lon"], s["v_lat"], o["v_lon"], o["v_lat"]) > POSITION_TOLERANCE_M for o in out):
                out.append(s)
            continue
        key = cast("str", _norm(attribute, s))
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _display(attribute: str, st: dict[str, Any]) -> str:
    how = SCALAR_ATTRIBUTES[attribute]
    if how == "position":
        return f"{st['v_lat']:.6f}, {st['v_lon']:.6f}"
    return str(st[how])


def _site_columns() -> list[tuple[str, pa.DataType]]:
    cols: list[tuple[str, pa.DataType]] = [
        ("site_id", pa.string()),
        ("site_namespace", pa.string()),
        ("site_key", pa.string()),
        ("anchor_uid", pa.string()),
        ("sources", pa.list_(pa.string())),
        ("n_members", pa.int32()),
    ]
    for attribute, how in SCALAR_ATTRIBUTES.items():
        if how == "position":
            cols += [("lon", pa.float64()), ("lat", pa.float64()), ("coord_accuracy_m", pa.float64())]
        elif how == "v_num":
            cols.append((attribute, pa.float64()))
            cols.append((f"{attribute}_qualifier", pa.string()))
        else:
            cols.append((attribute, pa.string()))
        cols += [
            (f"{attribute}__source_id", pa.string()),
            (f"{attribute}__origin", pa.string()),
            (f"{attribute}__confidence", pa.float64()),
            (f"{attribute}__statement_id", pa.string()),
            (f"{attribute}__n_values", pa.int32()),
        ]
    cols += [
        ("commodity_codes", pa.list_(pa.string())),
        ("n_conflicts", pa.int32()),
        ("conflict_attributes", pa.list_(pa.string())),
        ("n_statements", pa.int32()),
        ("n_documents", pa.int32()),
        ("n_narratives", pa.int32()),
    ]
    return cols


SITE_SCHEMA = pa.schema(_site_columns())


class _Clusters:
    """Union-find over subject uids; the root of a set is its smallest uid, so the result does not depend on order."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def add(self, uid: str) -> None:
        self.parent.setdefault(uid, uid)

    def find(self, uid: str) -> str:
        self.add(uid)
        root = uid
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[uid] != root:
            self.parent[uid], uid = root, self.parent[uid]
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            low, high = (ra, rb) if ra < rb else (rb, ra)
            self.parent[high] = low

    def groups(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = defaultdict(list)
        for uid in self.parent:
            out[self.find(uid)].append(uid)
        return out


@dataclass(frozen=True)
class _Listing:
    source_id: str
    namespace: str
    key: str

    @property
    def subject(self) -> str:
        return f"{self.namespace}:{self.key}"

    @property
    def record(self) -> str:
        return f"{self.source_id}:{self.key}"


def _listings(statements: pa.Table, register: Sequence[RegisterSource]) -> list[_Listing]:
    """Every (source, subject) a source's site tables list, in a fixed order."""
    found: set[_Listing] = set()
    for r in register:
        if not r.tables:
            continue
        mine = (
            where_in(where_equal(statements, "source_id", r.source_id), "source_table", list(r.tables))
            .select(["site_namespace", "site_key"])
            .group_by(["site_namespace", "site_key"])
            .aggregate([])
        )
        for ns, key in zip(mine["site_namespace"].to_pylist(), mine["site_key"].to_pylist(), strict=True):
            found.add(_Listing(r.source_id, str(ns), str(key)))
    return sorted(found, key=lambda x: (x.source_id, x.namespace, len(x.key), x.key))


def _subjects(statements: pa.Table) -> list[str]:
    return [
        f"{n}:{k}"
        for n, k in zip(statements["site_namespace"].to_pylist(), statements["site_key"].to_pylist(), strict=True)
    ]


def build_registry(
    statements: pa.Table,
    register: Sequence[RegisterSource],
    *,
    previous_sites: pa.Table | None = None,
    previous_aliases: pa.Table | None = None,
) -> Registry:
    """Join the records of every source into sites and build the view. Pure; the same input, the same output."""
    sources = {r.source_id: r for r in register}
    rank = {r.source_id: i for i, r in enumerate(sorted(register, key=lambda r: (r.priority, r.source_id)))}
    listings = _listings(statements, register)
    by_subject: dict[str, list[_Listing]] = defaultdict(list)
    for li in listings:
        by_subject[li.subject].append(li)

    clusters = _Clusters()
    for subject in by_subject:
        clusters.add(subject)
    links: dict[str, tuple[str, str, str | None, float | None, str | None]] = {}  # uid -> basis, to, evidence, d, name

    # 2. declared keys
    same = where_equal(where_equal(statements, "attribute", "same_as"), "v_ref_kind", "site")
    for subject, other, sid in zip(
        _subjects(same), same["v_ref_key"].to_pylist(), same["statement_id"].to_pylist(), strict=True
    ):
        if other is None:
            continue
        clusters.union(subject, str(other))
        links.setdefault(str(other), ("same_as", subject, str(sid), None, None))
        links.setdefault(subject, ("same_as", str(other), str(sid), None, None))

    # positions and names of every listed subject, from its own sources' statements
    points = _points(statements, by_subject)

    # 3. position and name
    attached = _attach(clusters, by_subject, sources, points, links)

    # sites
    groups = clusters.groups()
    sites_of: dict[str, list[str]] = {}
    for root, members in groups.items():
        if any(m in by_subject for m in members):
            sites_of[root] = sorted(members, key=lambda u: (len(u), u))

    def anchor_of(members: list[str]) -> _Listing:
        all_listed = [li for m in members for li in by_subject.get(m, [])]
        registers = [li for li in all_listed if sources[li.source_id].match is None] or all_listed
        return min(registers, key=lambda li: (sources[li.source_id].priority, li.source_id, len(li.key), li.key))

    anchors = {root: anchor_of(members) for root, members in sites_of.items()}
    ids = {root: site_id(a.record) for root, a in anchors.items()}
    order = sorted(sites_of, key=lambda r: (anchors[r].source_id, len(anchors[r].key), anchors[r].key))
    site_of_subject = {m: ids[root] for root, members in sites_of.items() for m in members}

    sites, conflicts, counts = _view(statements, order, sites_of, anchors, ids, by_subject, rank, site_of_subject)
    members = _members(order, sites_of, anchors, ids, by_subject, links)
    aliases, retired_unaliased = _aliases(
        order, sites_of, anchors, ids, by_subject, register, previous_sites, previous_aliases
    )
    summary: dict[str, Any] = {
        "sites": len(order),
        "records": len(listings),
        "records_by_source": dict(sorted(Counter(li.source_id for li in listings).items())),
        "sites_by_anchor_source": dict(sorted(Counter(anchors[r].source_id for r in order).items())),
        "joined_by": dict(sorted(Counter(b[0] for b in links.values()).items())),
        "attached": attached,
        "conflicts": counts["conflicts"],
        "cross_source_conflicts": counts["cross_source"],
        "conflicts_by_attribute": counts["by_attribute"],
    }
    return Registry(sites, conflicts, aliases, members, summary, retired_unaliased)


def _points(
    statements: pa.Table, by_subject: dict[str, list[_Listing]]
) -> dict[str, tuple[float | None, float | None, str | None]]:
    """For each listed subject: its position and its normalised name, from the best-ranked statement of each."""
    wanted = where_in(statements, "attribute", ["position", "name"])
    cols = wanted.select(
        ["site_namespace", "site_key", "attribute", "v_lon", "v_lat", "v_text", "statement_id"]
    ).to_pydict()
    out: dict[str, list[Any]] = {}
    for ns, key, attr, lon, lat, text, sid in zip(*cols.values(), strict=True):
        uid = f"{ns}:{key}"
        if uid not in by_subject:
            continue
        slot = out.setdefault(uid, [None, None, None, None, None])
        if attr == "position" and lon is not None and lat is not None and (slot[3] is None or sid < slot[3]):
            slot[0], slot[1], slot[3] = lon, lat, sid
        elif attr == "name" and (nk := name_key(text)) is not None and (slot[4] is None or sid < slot[4]):
            slot[2], slot[4] = nk, sid
    return {u: (s[0], s[1], s[2]) for u, s in out.items()}


def _attach(
    clusters: _Clusters,
    by_subject: dict[str, list[_Listing]],
    sources: dict[str, RegisterSource],
    points: dict[str, tuple[float | None, float | None, str | None]],
    links: dict[str, tuple[str, str, str | None, float | None, str | None]],
) -> dict[str, int]:
    groups = clusters.groups()
    attachable: list[tuple[str, MatchRule, list[str]]] = []
    grid: dict[tuple[int, int], list[tuple[float, float, str | None, str, str]]] = defaultdict(list)
    for root, members in groups.items():
        listed = [li for m in members for li in by_subject.get(m, [])]
        if not listed:
            continue
        rules = [sources[li.source_id].match for li in listed]
        if all(r is not None for r in rules):
            rule = MatchRule(
                within_m=min(cast("MatchRule", r).within_m for r in rules),
                copied_within_m=min(cast("MatchRule", r).copied_within_m for r in rules),
            )
            attachable.append((root, rule, sorted(m for m in members if m in by_subject)))
            continue
        for m in members:
            if m in by_subject and any(sources[li.source_id].match is None for li in by_subject[m]):
                lon, lat, nk = points.get(m, (None, None, None))
                if lon is not None and lat is not None:
                    grid[(math.floor(lon / _CELL), math.floor(lat / _CELL))].append((lon, lat, nk, m, root))
    done: Counter[str] = Counter()
    for root, rule, members in sorted(attachable, key=lambda a: a[0]):
        best: tuple[tuple[int, float, str], str, str, float, str | None] | None = None
        reach = max(rule.within_m, rule.copied_within_m)
        for m in members:
            lon, lat, nk = points.get(m, (None, None, None))
            if lon is None or lat is None:
                continue
            steps = math.ceil(reach / (_M_PER_DEGREE * _CELL * max(math.cos(math.radians(lat)), 0.2))) + 1
            ci, cj = math.floor(lon / _CELL), math.floor(lat / _CELL)
            for di in range(-steps, steps + 1):
                for dj in range(-steps, steps + 1):
                    for qlon, qlat, qnk, quid, qroot in grid.get((ci + di, cj + dj), ()):
                        d = _metres(lon, lat, qlon, qlat)
                        if nk is not None and nk == qnk and d <= rule.within_m:
                            score = (0, d, qroot)
                        elif d <= rule.copied_within_m:
                            score = (1, d, qroot)
                        else:
                            continue
                        if best is None or score < best[0]:
                            best = (score, m, quid, d, nk if score[0] == 0 else None)
        if best is None:
            done["standalone"] += 1
            continue
        score, m, quid, d, nk = best
        clusters.union(root, quid)
        basis = "position_name" if score[0] == 0 else "position"
        links[m] = (basis, quid, nk, round(d, 1), nk)
        done[basis] += 1
    return dict(sorted(done.items()))


def _view(
    statements: pa.Table,
    order: list[str],
    sites_of: dict[str, list[str]],
    anchors: dict[str, _Listing],
    ids: dict[str, str],
    by_subject: dict[str, list[_Listing]],
    rank: dict[str, int],
    site_of_subject: dict[str, str],
) -> tuple[pa.Table, pa.Table, dict[str, Any]]:
    subject = _subjects(statements)
    site_col = [site_of_subject.get(s) for s in subject]
    attrs = statements["attribute"].to_pylist()

    # the single-valued attributes, by site
    keep = [i for i, a in enumerate(attrs) if a in SCALAR_ATTRIBUTES and site_col[i] is not None]
    cols = [
        "statement_id", "source_id", "attribute", "origin", "confidence", "v_text", "v_num", "v_qualifier",
        "v_term_code", "v_lon", "v_lat", "v_accuracy_m", "v_start",
    ]  # fmt: skip
    picked = statements.take(pa.array(keep, pa.int64())).select(cols).to_pylist()
    by_site: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for i, st in zip(keep, picked, strict=True):
        by_site[cast("str", site_col[i])][st["attribute"]].append(st)

    commodities: dict[str, set[str]] = defaultdict(set)
    n_all: Counter[str] = Counter(s for s in site_col if s is not None)
    n_narr: Counter[str] = Counter()
    cited: set[tuple[str, str]] = set()
    codes = statements["v_term_code"].to_pylist()
    refs = statements["v_ref_key"].to_pylist()
    for i, a in enumerate(attrs):
        sid = site_col[i]
        if sid is None:
            continue
        code, ref = codes[i], refs[i]
        if a == "commodity" and code is not None:
            commodities[sid].add(str(code))
        elif a == "narrative":
            n_narr[sid] += 1
        elif a == "site_document" and ref is not None:
            cited.add((sid, str(ref)))
    docs: Counter[str] = Counter(s for s, _ in cited)

    rows: dict[str, list[Any]] = {name: [] for name in SITE_SCHEMA.names}
    conflict_rows: list[dict[str, Any]] = []
    for root in order:
        sid, anchor = ids[root], anchors[root]
        listed = [li for m in sites_of[root] for li in by_subject.get(m, [])]
        rows["site_id"].append(sid)
        rows["site_namespace"].append(anchor.namespace)
        rows["site_key"].append(anchor.key)
        rows["anchor_uid"].append(anchor.record)
        rows["sources"].append(sorted({li.source_id for li in listed}, key=lambda s: (rank.get(s, 999), s)))
        rows["n_members"].append(len({li.record for li in listed}))
        conflicted: list[str] = []
        for attribute, how in SCALAR_ATTRIBUTES.items():
            candidates = [s for s in by_site[sid].get(attribute, []) if _norm(attribute, s) is not None]
            candidates.sort(key=lambda s: (rank.get(s["source_id"], 999), -s["confidence"], s["statement_id"]))
            best = candidates[0] if candidates else None
            if how == "position":
                rows["lon"].append(best["v_lon"] if best else None)
                rows["lat"].append(best["v_lat"] if best else None)
                rows["coord_accuracy_m"].append(best["v_accuracy_m"] if best else None)
            elif how == "v_num":
                rows[attribute].append(best["v_num"] if best else None)
                rows[f"{attribute}_qualifier"].append(best["v_qualifier"] if best else None)
            else:
                rows[attribute].append(best[how] if best else None)
            rows[f"{attribute}__source_id"].append(best["source_id"] if best else None)
            rows[f"{attribute}__origin"].append(best["origin"] if best else None)
            rows[f"{attribute}__confidence"].append(best["confidence"] if best else None)
            rows[f"{attribute}__statement_id"].append(best["statement_id"] if best else None)
            rows[f"{attribute}__n_values"].append(len(candidates))
            distinct = _distinct(attribute, candidates)
            if len(distinct) > 1:
                conflicted.append(attribute)
                conflict_rows.append(
                    {
                        "site_id": sid,
                        "site_key": anchor.key,
                        "attribute": attribute,
                        "n_values": len(distinct),
                        "values": [_display(attribute, s) for s in distinct],
                        "sources": sorted({s["source_id"] for s in candidates}),
                        "statement_ids": [s["statement_id"] for s in candidates],
                        "cross_source": len({s["source_id"] for s in candidates}) > 1,
                    }
                )
        rows["commodity_codes"].append(sorted(commodities.get(sid, ())))
        rows["n_conflicts"].append(len(conflicted))
        rows["conflict_attributes"].append(conflicted)
        rows["n_statements"].append(n_all[sid])
        rows["n_documents"].append(docs[sid])
        rows["n_narratives"].append(n_narr[sid])
    counts: dict[str, Any] = {
        "conflicts": len(conflict_rows),
        "cross_source": sum(1 for c in conflict_rows if c["cross_source"]),
        "by_attribute": dict(sorted(Counter(c["attribute"] for c in conflict_rows).items())),
    }
    return (
        pa.Table.from_pydict(rows, schema=SITE_SCHEMA),
        pa.Table.from_pylist(conflict_rows, schema=CONFLICT_SCHEMA),
        counts,
    )


def _members(
    order: list[str],
    sites_of: dict[str, list[str]],
    anchors: dict[str, _Listing],
    ids: dict[str, str],
    by_subject: dict[str, list[_Listing]],
    links: dict[str, tuple[str, str, str | None, float | None, str | None]],
) -> pa.Table:
    rows: list[dict[str, Any]] = []
    for root in order:
        anchor = anchors[root]
        for uid in sites_of[root]:
            ns, _, key = uid.partition(":")
            basis, to, evidence, distance, _name = links.get(uid, ("key", None, None, None, None))
            listed = by_subject.get(uid) or [None]
            for li in listed:
                is_anchor = li == anchor
                rows.append(
                    {
                        "site_id": ids[root],
                        "member_uid": uid,
                        "namespace": ns,
                        "key": key,
                        "source_id": li.source_id if li else None,
                        "record_uid": li.record if li else None,
                        "anchor": is_anchor,
                        "basis": "anchor" if is_anchor else basis,
                        "linked_to": None if is_anchor else (to or anchor.subject),
                        "distance_m": None if is_anchor else distance,
                        "evidence": None if is_anchor else evidence,
                        "rule_version": MATCH_RULE_VERSION if basis.startswith("position") and not is_anchor else None,
                    }
                )
    return pa.Table.from_pylist(rows, schema=MEMBER_SCHEMA)


def _aliases(
    order: list[str],
    sites_of: dict[str, list[str]],
    anchors: dict[str, _Listing],
    ids: dict[str, str],
    by_subject: dict[str, list[_Listing]],
    register: Iterable[RegisterSource],
    previous_sites: pa.Table | None,
    previous_aliases: pa.Table | None,
) -> tuple[pa.Table, list[str]]:
    register = list(register)
    rows: list[dict[str, str | None]] = []
    record_site: dict[str, str] = {}
    for root in order:
        sid, anchor = ids[root], anchors[root]
        listed = [li for m in sites_of[root] for li in by_subject.get(m, [])]
        for li in listed:
            record_site[li.record] = sid
            if li.record != anchor.record:
                rows.append(
                    {
                        "alias_id": li.record,
                        "site_id": sid,
                        "alias_kind": "native",
                        "source_id": li.source_id,
                        "reason": "another record of the site",
                    }
                )
        anchor_priority = next(r.priority for r in register if r.source_id == anchor.source_id)
        for r in register:
            if r.match is not None or anchor.namespace not in r.namespaces or r.priority >= anchor_priority:
                continue
            if any(li.source_id == r.source_id for li in by_subject.get(anchor.subject, [])):
                continue
            # an outranking source of the namespace that does not list the site yet: if it ever does, the anchor moves
            rows.append(
                {
                    "alias_id": f"{r.source_id}:{anchor.key}",
                    "site_id": sid,
                    "alias_kind": "future",
                    "source_id": r.source_id,
                    "reason": "the record the site would have if this source listed it",
                }
            )
    current = set(ids.values())
    unaliased: list[str] = []
    if previous_aliases is not None:  # redirects outlive the edition that made them
        for a in previous_aliases.to_pylist():
            if a["alias_kind"] == "retired" and a["alias_id"] not in current:
                rows.append(dict(a))
    if previous_sites is not None:
        prev = dict(zip(previous_sites["site_id"].to_pylist(), previous_sites["anchor_uid"].to_pylist(), strict=True))
        for old, record in sorted(prev.items()):
            if old in current:
                continue
            if record in record_site:
                rows.append(
                    {
                        "alias_id": old,
                        "site_id": record_site[record],
                        "alias_kind": "retired",
                        "source_id": None,
                        "reason": "the site's anchor record changed",
                    }
                )
            else:
                unaliased.append(str(old))
    seen: set[tuple[str, str]] = set()
    unique = []
    for r in rows:
        k = (str(r["alias_id"]), str(r["alias_kind"]))
        if k not in seen:
            seen.add(k)
            unique.append(r)
    unique.sort(key=lambda r: (str(r["alias_kind"]), str(r["alias_id"])))
    # a retired id that points at an id that was itself retired is repointed to the live one
    live = {r["alias_id"]: r["site_id"] for r in unique if r["alias_kind"] == "retired"}
    for r in unique:
        while r["alias_kind"] == "retired" and r["site_id"] in live and r["site_id"] not in current:
            r["site_id"] = live[r["site_id"]]
    return pa.Table.from_pylist(unique, schema=ALIAS_SCHEMA), unaliased
