"""Silver -> gold: the golden-record entity layer (one row per real-world site).

Every site with coordinates is in gold, whatever its status. "Abandoned" is the
`is_legacy` flag, not a restriction on what is kept.

    python -m ama.gold                     # write data/gold/
    python -m ama.gold --report PATH       # also write the resolution report (markdown)

Resolution follows docs/SPEC.md section 7:

1. candidate pairs: rows of different sources within MAX_DIST_M (grid blocking on
   CELL_DEG cells plus enough neighbours to cover the radius, then haversine);
2. edges, strongest first: `pin` (catalog/pins/merges.yaml), `xref` (a source's mapping
   file declares a bronze field that carries another source's native id; any distance),
   `name_exact` (identical names, one national and one regional row, up to
   NAME_EXACT_MAX_M, regional side unique) and `name_geo` (similarity and distance,
   NAME_GEO_RULES); every name rule applies the qualifier guard (QUALIFIER_TOKENS);
3. clustering: edges by descending score, union unless the result would hold two rows
   of one source, two different non-null admin1 values (a pin overrides both) or a pair
   listed under `split`;
4. survivorship: members ordered by (priority, site_uid); the first is the anchor.

Runs outside CocoIndex on purpose: it is a whole-dataset step (seconds in DuckDB),
so per-item memoisation buys nothing. Output is deterministic: every query that can
tie has an explicit ORDER BY on a unique key, and nothing reads the clock.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import json
import math
import pathlib
import sys

import duckdb
import pyarrow as pa
import pyarrow.compute  # noqa: F401
import pyarrow.parquet as pq
import yaml

from . import attributes, config, schema, transform
from .store import Store, local_layer, open_store, sha256_etag

GOLD = "ama://gold"

# Starting values from SPEC section 7. They are not measured; docs/resolution-report.md
# reports what they do on the real data.
MAX_DIST_M = 500.0
CELL_DEG = 0.01
NAME_STOP_TOKENS = ["MINE", "MINES", "PROSPECT", "WORKINGS", "SHAFT", "NO"]
# (minimum similarity, maximum distance in metres, needs a shared commodity code when
# both rows have codes)
NAME_GEO_RULES = [(0.92, 500.0, False), (0.85, 100.0, True)]
# name_exact: identical normalised names, one national and one regional row.
NAME_EXACT_MAX_M = 5000.0
NAME_EXACT_MIN_CHARS = 6
# Qualifier guard: two names whose qualifier sets differ never match by name. Any run of
# digits is also a qualifier.
QUALIFIER_TOKENS = [
    "NORTH",
    "SOUTH",
    "EAST",
    "WEST",
    "CENTRAL",
    "UPPER",
    "LOWER",
    "NEW",
    "OLD",
    "EXTENDED",
    "DEEPS",
    "I",
    "II",
    "III",
    "IV",
    "V",
    "VI",
    "VII",
    "VIII",
    "IX",
    "X",
]
RULE_RANK = {"pin": 0, "xref": 1, "name_exact": 2, "name_geo": 3}
RULE_RANK_SQL = "CASE rule " + " ".join(f"WHEN '{k}' THEN {v}" for k, v in RULE_RANK.items()) + " END"
EARTH_RADIUS_M = 6371008.8
# SPEC section 9: a feature with no site reference joins the nearest gold site within this radius.
FEATURE_LINK_M = 250.0

HAVERSINE_SQL = (
    "2 * {r} * asin(sqrt(pow(sin(radians({lat2} - {lat1}) / 2), 2) + "
    "cos(radians({lat1})) * cos(radians({lat2})) * pow(sin(radians({lon2} - {lon1}) / 2), 2)))"
)


def haversine_sql(a: str, b: str) -> str:
    return HAVERSINE_SQL.format(r=EARTH_RADIUS_M, lat1=f"{a}.lat", lon1=f"{a}.lon", lat2=f"{b}.lat", lon2=f"{b}.lon")


def ama_id(anchor_site_uid: str) -> str:
    digest = hashlib.sha1(anchor_site_uid.encode()).digest()
    return "AMA-" + base64.b32encode(digest).decode()[:10]


# --------------------------------------------------------------------------- inputs


def pins_path() -> pathlib.Path:
    return config.CATALOG / "pins" / "merges.yaml"


def load_pins(path: pathlib.Path | None = None) -> dict[str, list[tuple[str, str]]]:
    """`merge` and `split` lists of [site_uid, site_uid] pairs, normalised and sorted."""
    path = path or pins_path()
    doc = (yaml.safe_load(path.read_text()) if path.exists() else None) or {}
    out: dict[str, list[tuple[str, str]]] = {}
    for key in ("merge", "split"):
        pairs = set()
        for item in doc.get(key) or []:
            if not (isinstance(item, (list, tuple)) and len(item) == 2 and all(isinstance(x, str) for x in item)):
                raise ValueError(f"{path}: every {key} entry must be a pair of site_uids, got {item!r}")
            a, b = sorted(item)
            if a == b:
                raise ValueError(f"{path}: {key} pair repeats {a}")
            pairs.add((a, b))
        out[key] = sorted(pairs)
    clash = set(out["merge"]) & set(out["split"])
    if clash:
        raise ValueError(f"{path}: pairs both merged and split: {sorted(clash)}")
    return out


def xref_specs(sources: dict[str, dict]) -> list[dict]:
    """Cross-reference declarations from the mapping files.

    A mapping may carry a top-level list
        xref:
          - {from: <bronze field>, source: <other source_id>, sep: ";"}   # sep optional
    meaning that field of this source's rows holds native ids of the other source.
    """
    specs = []
    for sid in sorted(sources):
        path = config.CATALOG / "mappings" / f"{sid}.yaml"
        if not path.exists():
            continue
        for x in config.mapping(sid).get("xref") or []:
            if x.get("source") not in sources or x["source"] == sid:
                raise ValueError(f"{sid}: xref target {x.get('source')!r} must be another catalogued source")
            specs.append({"source_id": sid, "from": x["from"], "target": x["source"], "sep": x.get("sep")})
    return specs


def load_silver(con: duckdb.DuckDBPyConnection, silver_glob: str | None = None) -> None:
    glob = silver_glob or str(config.DATA / "silver" / "*" / "*.parquet")
    con.execute(
        f"CREATE TABLE silver AS SELECT * FROM read_parquet('{glob}') WHERE lon IS NOT NULL AND lat IS NOT NULL"
    )


def load_sources(con: duckdb.DuckDBPyConnection, sources: dict[str, dict]) -> None:
    rows = sorted(
        (sid, int(s["priority"]), s.get("admin1") is not None, bool(s.get("attach_only"))) for sid, s in sources.items()
    )
    con.execute("CREATE TABLE src (source_id VARCHAR, priority INTEGER, regional BOOLEAN, attach_only BOOLEAN)")
    if rows:
        con.executemany("INSERT INTO src VALUES (?, ?, ?, ?)", rows)
    missing = con.execute("SELECT DISTINCT source_id FROM silver ANTI JOIN src USING (source_id) ORDER BY 1").fetchall()
    if missing:
        raise ValueError(f"silver sources missing from the catalogue: {[m[0] for m in missing]}")


def load_xrefs(con: duckdb.DuckDBPyConnection, specs: list[dict], bronze_root: pathlib.Path | None = None) -> None:
    """Table xref(a, b): silver row `a` declares silver row `b` (of another source)."""
    bronze_root = bronze_root or config.DATA / "bronze"
    con.execute("CREATE TABLE xref_raw (a VARCHAR, b VARCHAR)")
    for x in specs:
        glob = str(bronze_root / x["source_id"] / "*.parquet")
        cols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{glob}')").fetchall()}
        if x["from"] not in cols:
            raise ValueError(f"{x['source_id']}: xref field {x['from']!r} is not a bronze column")
        val = f'CAST("{x["from"]}" AS VARCHAR)'
        parts = f"string_split({val}, '{x['sep']}')" if x["sep"] else f"[{val}]"
        con.execute(
            f"""INSERT INTO xref_raw
                SELECT DISTINCT '{x["source_id"]}:' || _native_id, '{x["target"]}:' || trim(v)
                FROM (SELECT _native_id, unnest({parts}) AS v FROM read_parquet('{glob}') WHERE {val} IS NOT NULL)
                WHERE trim(v) <> ''"""
        )
    # Only links between two rows that are both in silver with coordinates count.
    con.execute(
        """CREATE TABLE xref AS
           SELECT DISTINCT least(x.a, x.b) AS a, greatest(x.a, x.b) AS b
           FROM xref_raw x JOIN silver sa ON sa.site_uid = x.a JOIN silver sb ON sb.site_uid = x.b
           WHERE sa.source_id <> sb.source_id"""
    )


# --------------------------------------------------------------------------- matching


def _sql_list(items: list[str]) -> str:
    return "[" + ", ".join(f"'{t}'" for t in items) + "]"


def normalised_names(con: duckdb.DuckDBPyConnection) -> None:
    """Table nm(site_uid, n, q): every name and alt name, upper case, punctuation stripped,
    stop tokens dropped (n), and its sorted qualifier tokens (q). Names that normalise to
    nothing are left out."""
    stops = _sql_list(NAME_STOP_TOKENS)
    quals = _sql_list(QUALIFIER_TOKENS)
    con.execute(
        f"""CREATE TABLE nm AS
            SELECT site_uid, n,
                   list_sort(list_distinct(list_concat(
                     list_filter(string_split(n, ' '), lambda t: list_contains({quals}, t)),
                     regexp_extract_all(n, '[0-9]+')))) AS q
            FROM (SELECT DISTINCT site_uid, n FROM (
              SELECT site_uid,
                     array_to_string(list_filter(
                       string_split(trim(regexp_replace(strip_accents(upper(x)), '[^A-Z0-9]+', ' ', 'g')), ' '),
                       lambda t: t <> '' AND NOT list_contains({stops}, t)), ' ') AS n
              FROM (SELECT site_uid, unnest(list_prepend(name, coalesce(alt_names, []))) AS x FROM silver)
              WHERE x IS NOT NULL)
            WHERE n <> '')"""
    )


def near_pairs(
    con: duckdb.DuckDBPyConnection, table: str, radius_m: float, where: str = "TRUE", one_national: bool = False
) -> None:
    """Table `table`(a, b, dist_m): rows of different sources within radius_m, a < b.
    With one_national, only pairs of one national and one regional row.

    Blocking: CELL_DEG cells; each row looks at enough neighbouring cells to cover the
    radius at its latitude (more columns of cells towards the poles), so no pair inside
    the radius is missed anywhere on the globe."""
    cell_m = CELL_DEG * math.pi / 180 * EARTH_RADIUS_M  # metres per cell of latitude
    ky = math.ceil(radius_m / cell_m)
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE _pts AS
            SELECT site_uid, source_id, lon, lat, regional,
                   CAST(floor(lat / {CELL_DEG}) AS BIGINT) AS cy,
                   CAST(floor(lon / {CELL_DEG}) AS BIGINT) AS cx,
                   CAST(ceil({radius_m} / ({cell_m} * greatest(cos(radians(least(abs(lat) + {2 * ky * CELL_DEG + CELL_DEG}, 89.0))), 1e-3))) AS BIGINT) AS kx
            FROM silver JOIN src USING (source_id) WHERE {where}"""
    )
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE _exp AS
            SELECT site_uid, source_id, regional, lon, lat, cy + dy AS ncy, cx + dx AS ncx
            FROM (SELECT p.*, dy, unnest(range(-kx, kx + 1)) AS dx
                  FROM _pts p CROSS JOIN range(-{ky}, {ky + 1}) t(dy))"""
    )
    con.execute(
        f"""CREATE TABLE {table} AS
            SELECT a, b, dist_m FROM (
              SELECT e.site_uid AS a, p.site_uid AS b, {haversine_sql("e", "p")} AS dist_m
              FROM _exp e JOIN _pts p ON p.cy = e.ncy AND p.cx = e.ncx
              WHERE e.site_uid < p.site_uid AND e.source_id <> p.source_id{" AND e.regional <> p.regional" if one_national else ""})
            WHERE dist_m <= {radius_m}"""
    )
    con.execute("DROP TABLE _pts; DROP TABLE _exp")


def score_pairs(con: duckdb.DuckDBPyConnection, table: str, out: str) -> None:
    """Add name similarity and commodity flags to a pair table.

    sim is the maximum Jaro-Winkler over name pairs whose qualifier sets agree (the
    qualifier guard); raw_sim ignores the guard and is kept for the report."""
    con.execute(
        f"""CREATE TABLE {out} AS
            WITH sim AS (
              SELECT p.a, p.b, max(jaro_winkler_similarity(na.n, nb.n)) FILTER (WHERE na.q = nb.q) AS sim,
                     max(jaro_winkler_similarity(na.n, nb.n)) AS raw_sim
              FROM {table} p JOIN nm na ON na.site_uid = p.a JOIN nm nb ON nb.site_uid = p.b
              GROUP BY p.a, p.b)
            SELECT p.a, p.b, p.dist_m, sim.sim, sim.raw_sim,
                   coalesce(list_has_any(sa.commodity_codes, sb.commodity_codes), false) AS shared_commodity,
                   coalesce(len(sa.commodity_codes), 0) > 0 AND coalesce(len(sb.commodity_codes), 0) > 0 AS both_coded
            FROM {table} p
            JOIN silver sa ON sa.site_uid = p.a JOIN silver sb ON sb.site_uid = p.b
            LEFT JOIN sim ON sim.a = p.a AND sim.b = p.b"""
    )


def name_geo_condition(sim: str = "sim") -> str:
    terms = []
    for min_sim, max_dist, needs_shared in NAME_GEO_RULES:
        t = f"({sim} >= {min_sim} AND dist_m <= {max_dist}"
        terms.append(t + (" AND (shared_commodity OR NOT both_coded))" if needs_shared else ")"))
    return "(" + " OR ".join(terms) + ")"


def name_exact_pairs(con: duckdb.DuckDBPyConnection) -> None:
    """Table exact(a, b, dist_m, n, nat_uid, unique_side): national-regional pairs within
    NAME_EXACT_MAX_M sharing an identical normalised name of at least NAME_EXACT_MIN_CHARS
    characters. unique_side is true when no other row of the regional row's source has that
    name within NAME_EXACT_MAX_M of the national row; only those pairs become edges."""
    near_pairs(con, "_near_x", NAME_EXACT_MAX_M, one_national=True)
    con.execute(
        f"""CREATE TABLE exact AS
            WITH x AS (
              SELECT p.a, p.b, p.dist_m, na.n,
                     CASE WHEN ra.regional THEN p.b ELSE p.a END AS nat_uid,
                     CASE WHEN ra.regional THEN sa.source_id ELSE sb.source_id END AS reg_source
              FROM _near_x p
              JOIN nm na ON na.site_uid = p.a JOIN nm nb ON nb.site_uid = p.b AND nb.n = na.n
              JOIN silver sa ON sa.site_uid = p.a JOIN silver sb ON sb.site_uid = p.b
              JOIN src ra ON ra.source_id = sa.source_id
              WHERE length(na.n) >= {NAME_EXACT_MIN_CHARS})
            SELECT a, b, dist_m, n, nat_uid,
                   count(*) OVER (PARTITION BY nat_uid, reg_source, n) = 1 AS unique_side
            FROM x"""
    )
    con.execute("DROP TABLE _near_x")


def build_edges(con: duckdb.DuckDBPyConnection, pins: dict) -> None:
    """Table edges(a, b, rule, score, dist_m): one row per pair, its strongest rule."""
    con.execute("CREATE TABLE pin (a VARCHAR, b VARCHAR)")
    if pins["merge"]:
        con.executemany("INSERT INTO pin VALUES (?, ?)", pins["merge"])
    stale = con.execute(
        "SELECT a, b FROM pin WHERE a NOT IN (SELECT site_uid FROM silver) OR b NOT IN (SELECT site_uid FROM silver) ORDER BY a, b"
    ).fetchall()
    for a, b in stale:
        print(
            f"gold: warning: pinned merge {a} + {b} names a row not in silver (or without coordinates); ignored",
            file=sys.stderr,
        )
    con.execute(
        f"""CREATE TABLE edges AS
            WITH e AS (
              SELECT a, b, 'pin' AS rule, 1.0 AS score FROM pin
              UNION ALL SELECT a, b, 'xref', 1.0 FROM xref
              UNION ALL SELECT DISTINCT a, b, 'name_exact', 1.0 FROM exact WHERE unique_side
              UNION ALL SELECT a, b, 'name_geo', sim FROM cand WHERE {name_geo_condition()}),
            ranked AS (
              SELECT e.*, row_number() OVER (PARTITION BY a, b ORDER BY {RULE_RANK_SQL}) AS k
              FROM e)
            SELECT r.a, r.b, r.rule, r.score, {haversine_sql("sa", "sb")} AS dist_m
            FROM ranked r JOIN silver sa ON sa.site_uid = r.a JOIN silver sb ON sb.site_uid = r.b
            WHERE k = 1"""
    )


def cluster(nodes: list[tuple[str, str, int, str | None]], edges: list[tuple], splits: list[tuple[str, str]]):
    """Greedy union over edges already sorted strongest first.

    nodes: (site_uid, source_id, priority, admin1). edges: (a, b, rule, score, dist_m).
    Only a pin may join two rows of one source or two rows with different non-null admin1.
    Returns (root of each site_uid, accepted edges, refused edges with the reason)."""
    parent = {u: u for u, *_ in nodes}
    members = {u: [u] for u in parent}
    sources = {u: {s} for u, s, *_ in nodes}
    regions = {u: {r} - {None} for u, _, _, r in nodes}
    split_with: dict[str, set[str]] = {}
    for a, b in splits:
        split_with.setdefault(a, set()).add(b)
        split_with.setdefault(b, set()).add(a)

    def find(u: str) -> str:
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u

    accepted, refused = [], []
    for e in edges:
        a, b, rule = e[0], e[1], e[2]
        ra, rb = find(a), find(b)
        if ra == rb:
            continue  # already together; the edge adds nothing
        small, large = (ra, rb) if len(members[ra]) <= len(members[rb]) else (rb, ra)
        large_set = set(members[large])
        if any(split_with.get(u, set()) & large_set for u in members[small]):
            if rule == "pin":
                raise ValueError(f"pinned merge {a} + {b} would join a pinned split")
            refused.append((*e, "split"))
            continue
        if rule != "pin" and sources[ra] & sources[rb]:
            refused.append((*e, "same_source"))
            continue
        if rule != "pin" and regions[ra] and regions[rb] and regions[ra] != regions[rb]:
            refused.append((*e, "cross_region"))
            continue
        # Deterministic root: the smaller site_uid of the two roots.
        keep, drop = (ra, rb) if ra < rb else (rb, ra)
        parent[drop] = keep
        members[keep] = members[keep] + members.pop(drop)
        sources[keep] = sources[keep] | sources.pop(drop)
        regions[keep] = regions[keep] | regions.pop(drop)
        accepted.append(e)
    return {u: find(u) for u in parent}, accepted, refused


def attach(
    nodes: list[tuple[str, str, int, str | None]],
    edges: list[tuple],
    root: dict[str, str],
    attach_sources: set[str],
    splits: list[tuple[str, str]],
):
    """Second pass for `attach_only` sources: after every other row is clustered, each such
    row joins at most one existing site, by its best edge that passes the guards. It never
    bridges two sites (it has one edge), never pulls a site in through another attach-only
    row, and a row with no accepted edge is its own site.

    Order of candidate edges (SPEC section 7): rule strength, then score (higher first), then
    distance, then the target site's anchor priority, then the anchor's site_uid, then the
    row's own site_uid. Guards, unless the edge is a pin: a different source from every member,
    no different non-null region, and the site's anchor must have strictly higher priority
    (lower number) than the row, so the anchor never changes. Returns (root of each attached row,
    accepted edges, refused edges with the reason)."""
    info = {u: (s, p, r) for u, s, p, r in nodes}
    members: dict[str, list[str]] = {}
    for u, s, *_ in nodes:
        if s not in attach_sources:
            members.setdefault(root[u], []).append(u)
    anchor = {r: min((info[u][1], u) for u in us) for r, us in members.items()}
    sources = {r: {info[u][0] for u in us} for r, us in members.items()}
    regions = {r: {info[u][2] for u in us} - {None} for r, us in members.items()}
    split_with: dict[str, set[str]] = {}
    for a, b in splits:
        split_with.setdefault(a, set()).add(b)
        split_with.setdefault(b, set()).add(a)
    cands = []
    for e in edges:
        a, b, rule, score, dist = e
        a_att, b_att = info[a][0] in attach_sources, info[b][0] in attach_sources
        if a_att == b_att:
            continue  # two attach-only rows never join each other; non-attach edges were clustered already
        u, o = (a, b) if a_att else (b, a)
        r = root[o]
        cands.append((RULE_RANK[rule], -score, dist, anchor[r][0], anchor[r][1], u, e, r))
    cands.sort(key=lambda c: c[:6])
    new_root: dict[str, str] = {}
    accepted, refused = [], []
    for *_, u, e, r in cands:
        if u in new_root:
            continue
        rule = e[2]
        if split_with.get(u, set()) & set(members[r]):
            if rule == "pin":
                raise ValueError(f"pinned merge {e[0]} + {e[1]} would join a pinned split")
            refused.append((*e, "split"))
            continue
        su, pu, ru = info[u]
        if rule != "pin":
            reason = (
                "same_source"
                if su in sources[r]
                else "cross_region"
                if ru and regions[r] and regions[r] != {ru}
                else "priority"
                if pu <= anchor[r][0]
                else None
            )
            if reason:
                refused.append((*e, reason))
                continue
        new_root[u] = r
        members[r].append(u)
        sources[r].add(su)
        if ru:
            regions[r].add(ru)
        accepted.append(e)
    return new_root, accepted, refused


def resolve(con: duckdb.DuckDBPyConnection, pins: dict | None = None) -> None:
    """Create members(anchor_site_uid, site_uid, match_rule, match_score) and the
    working tables cand, exact, edges, accepted, refused used by the report."""
    pins = pins if pins is not None else {"merge": [], "split": []}
    if "xref" not in {r[0] for r in con.execute("SHOW TABLES").fetchall()}:
        con.execute("CREATE TABLE xref (a VARCHAR, b VARCHAR)")
    normalised_names(con)
    near_pairs(con, "near", MAX_DIST_M)
    score_pairs(con, "near", "cand")
    name_exact_pairs(con)
    build_edges(con, pins)
    nodes = con.execute(
        "SELECT s.site_uid, s.source_id, p.priority, s.admin1 FROM silver s JOIN src p USING (source_id) ORDER BY s.site_uid"
    ).fetchall()
    attach_sources = {r[0] for r in con.execute("SELECT source_id FROM src WHERE attach_only ORDER BY 1").fetchall()}
    edges = con.execute(
        f"SELECT a, b, rule, score, dist_m FROM edges ORDER BY score DESC, {RULE_RANK_SQL}, dist_m, a, b"
    ).fetchall()
    src_of = {u: s for u, s, *_ in nodes}
    # First pass: every row of an ordinary source. Attach-only rows and their edges are left out,
    # so adding or removing such a source cannot change this result.
    main_nodes = [n for n in nodes if n[1] not in attach_sources]
    main_edges = [e for e in edges if src_of[e[0]] not in attach_sources and src_of[e[1]] not in attach_sources]
    root, accepted, refused = cluster(main_nodes, main_edges, pins["split"])
    # Second pass: attach-only rows.
    new_root, att_accepted, att_refused = attach(nodes, edges, root, attach_sources, pins["split"])
    root = {**root, **{u: new_root.get(u, u) for u, s, *_ in nodes if s in attach_sources}}

    # Anchor: lowest (priority, site_uid) in each cluster.
    prio = {u: p for u, _, p, _ in nodes}
    anchor: dict[str, str] = {}
    for u, _, p, _ in nodes:
        r = root[u]
        if r not in anchor or (p, u) < (prio[anchor[r]], anchor[r]):
            anchor[r] = u
    # Each non-anchor member is credited with its best accepted edge, by RULE_RANK, then
    # higher score, then the other end's site_uid. An ordinary row is credited only from the
    # first pass, so an attach-only row never changes how another member is described.
    best: dict[str, tuple] = {}

    def credit(u: str, other: str, rule: str, score: float) -> None:
        key = (RULE_RANK[rule], -score, other)
        if u not in best or key < best[u][0]:
            best[u] = (key, rule, score)

    for a, b, rule, score, _ in accepted:
        credit(a, b, rule, score)
        credit(b, a, rule, score)
    for a, b, rule, score, _ in att_accepted:
        u, other = (a, b) if src_of[a] in attach_sources else (b, a)
        credit(u, other, rule, score)
    accepted, refused = accepted + att_accepted, refused + att_refused
    rows = {"anchor_site_uid": [], "site_uid": [], "match_rule": [], "match_score": []}
    for u, *_ in nodes:
        a = anchor[root[u]]
        rule, score = ("self", 1.0) if u == a else best[u][1:]
        rows["anchor_site_uid"].append(a)
        rows["site_uid"].append(u)
        rows["match_rule"].append(rule)
        rows["match_score"].append(float(score))
    con.register("_members", pa.table(rows))
    con.execute("CREATE TABLE members AS SELECT * FROM _members")
    con.unregister("_members")
    cols = "a VARCHAR, b VARCHAR, rule VARCHAR, score DOUBLE, dist_m DOUBLE"
    con.execute(f"CREATE TABLE accepted ({cols})")
    con.execute(f"CREATE TABLE refused ({cols}, reason VARCHAR)")
    if accepted:
        con.executemany("INSERT INTO accepted VALUES (?, ?, ?, ?, ?)", accepted)
    if refused:
        con.executemany("INSERT INTO refused VALUES (?, ?, ?, ?, ?, ?)", refused)


# --------------------------------------------------------------------------- survivorship


def survive(con: duckdb.DuckDBPyConnection, sources: dict[str, dict] | None = None) -> tuple[pa.Table, pa.Table]:
    legacy = ", ".join(f"'{x}'" for x in schema.LEGACY_STATUS)
    order = "ORDER BY p.priority, s.site_uid"

    def first(col: str) -> str:
        return f"first(s.{col} {order}) FILTER (WHERE s.{col} IS NOT NULL)"

    # Position and its stated accuracy are one fact and come from the anchor together
    # (every member has a position, so the first non-null position is the anchor's).
    # country and admin1 come from the anchor; a site anchored on a national source takes the
    # region its own state column reports (admin1_reported), else stays unplaced. The resolver
    # never sees admin1_reported, so matching, merges and ids do not depend on it.
    model_agg, model_sel = _model_sql(order)
    sites = con.sql(
        f"""
        WITH agg AS (
          SELECT m.anchor_site_uid,
                 {first("name")} AS name,
                 list_sort(list_distinct(flatten(list(coalesce(s.alt_names, []))))) AS alt_names,
                 coalesce(first(s.status {order}) FILTER (WHERE s.status IS NOT NULL AND s.status <> 'UNKNOWN'), 'UNKNOWN') AS status,
                 {first("working_type")} AS working_type,
                 list_sort(list_distinct(flatten(list(coalesce(s.commodity_codes, []))))) AS commodity_codes,
                 {first("primary_commodity_code")} AS primary_commodity_code,
                 CAST(min(s.discovery_year) AS INTEGER) AS discovery_year,
                 bool_or(s.has_production) AS has_production,
                 max(s.depth_m) AS depth_m, max(s.length_m) AS length_m, max(s.width_m) AS width_m,
                 {first("description")} AS description,
                 CAST(count(*) AS INTEGER) AS member_count,
                 list_sort(list_distinct(list(s.source_id))) AS sources,
                 list_sort(list_distinct(list(s.licence) FILTER (WHERE s.licence IS NOT NULL))) AS licences{model_agg}
          FROM members m
          JOIN silver s ON s.site_uid = m.site_uid
          JOIN src p ON p.source_id = s.source_id
          GROUP BY m.anchor_site_uid)
        SELECT ama_id(g.anchor_site_uid) AS ama_id,
               g.name, g.alt_names, g.status, g.status IN ({legacy}) AS is_legacy, g.working_type,
               g.commodity_codes, g.primary_commodity_code, a.lon, a.lat, a.coord_accuracy_m,
               g.discovery_year, g.has_production, g.depth_m, g.length_m, g.width_m, g.description,
               a.country, coalesce(a.admin1, a.admin1_reported) AS admin1,
               g.anchor_site_uid, g.member_count, g.sources, g.licences{model_sel}
        FROM agg g
        JOIN silver a ON a.site_uid = g.anchor_site_uid
        ORDER BY ama_id
        """
    ).to_arrow_table()
    members = con.sql(
        """
        SELECT ama_id(m.anchor_site_uid) AS ama_id, m.site_uid, s.source_id,
               m.site_uid = m.anchor_site_uid AS is_anchor, m.match_rule, m.match_score
        FROM members m JOIN silver s USING (site_uid)
        ORDER BY ama_id, site_uid
        """
    ).to_arrow_table()
    # The value model (docs/SPEC-UOD.md): which member each surviving value rests on, its provenance and confidence.
    sources = sources if sources is not None else config.sources()
    attrs = attributes.attributes("site", "gold")
    want = {"site_uid", "source_id", "admin1_reported"} | {
        c for a in attrs if a.get("survivorship") != "derived_at_gold" for c in attributes.value_columns(a)
    }
    comp = [
        n
        for a in attrs
        for n in (a["id"] + attributes.PROV, a["id"] + attributes.CONF, a["id"] + attributes.BASIS)
        if a.get("survivorship") != "derived_at_gold"
    ]
    comp += [
        a["id"] + attributes.NOTE for a in attrs if "bound" in a.get("note_kinds", ())
    ]  # a bound travels with its value
    select = ", ".join([f"s.{c}" for c in sorted(want | set(comp))])
    rows = (
        con.sql(
            f"SELECT m.anchor_site_uid AS anchor, p.priority, {select} FROM members m "
            "JOIN silver s ON s.site_uid = m.site_uid JOIN src p ON p.source_id = s.source_id"
        )
        .to_arrow_table()
        .to_pylist()
    )
    derived_from = {sid: list(src["derived_from"]) for sid, src in sources.items() if src.get("derived_from")}
    sites = _derive_model(sites.cast(schema.GOLD_SITES_VALUES))
    out = attributes.site_companions(sites, rows, derived_from, attributes.reported_bases(sources))
    return out.cast(schema.GOLD_SITES), members.cast(schema.GOLD_MEMBERS)


@functools.lru_cache(maxsize=1)
def _eras() -> list[tuple[str, int | None, int | None]]:
    terms = config.ontology("mining_era")["terms"]
    return [(k, t.get("from_year"), t.get("to_year")) for k, t in terms.items() if "from_year" in t or "to_year" in t]


def era_of(year: int | None) -> str | None:
    """era_from_discovery_year_v1: the mining_era term whose [from_year, to_year) holds the year."""
    if year is None:
        return None
    return next((k for k, lo, hi in _eras() if (lo is None or year >= lo) and (hi is None or year < hi)), None)


def _derive_model(sites: pa.Table) -> pa.Table:
    """Gold columns derived at gold from other gold columns (survivorship derived_at_gold): era."""
    if "era" not in sites.column_names:
        return sites
    i = sites.column_names.index("era")
    return sites.set_column(
        i, sites.schema.field(i), pa.array([era_of(y) for y in sites["discovery_year"].to_pylist()], pa.string())
    )


def _model_sql(order: str) -> tuple[str, str]:
    """Aggregates and select items for the gold columns after GOLD_SITES_BASE (has_resource and the model's columns,
    schema.model_fields), by each attribute's survivorship in the registry (SPEC-UOD 5.3)."""
    agg, sel = [], []
    for f in schema.model_fields():
        a = next(x for x in attributes.entries("site", "gold") if f.name in attributes.columns(x))
        c, s_, unk = f.name, a["survivorship"], a.get("unknown_value")
        if s_ == "derived_at_gold":
            sel.append(f"NULL AS {c}")  # filled by site_companions' derivation pass (derive_model)
            continue
        if s_ == "union":
            e = f"list_sort(list_distinct(flatten(list(coalesce(s.{c}, [])))))"
        elif s_ in ("first_known", "anchor"):
            cond = f"s.{c} IS NOT NULL" + (f" AND s.{c} <> '{unk}'" if unk else "")
            e = f"first(s.{c} {order}) FILTER (WHERE {cond})"
            if s_ == "anchor":
                e = f"first(s.{c}) FILTER (WHERE s.site_uid = m.anchor_site_uid)"
            if unk:
                e = f"coalesce({e}, '{unk}')"
        elif s_ == "min":
            e = f"min(s.{c})"
        elif s_ == "max":
            e = f"bool_or(s.{c})" if a["type"] == "flag" else f"max(s.{c})"
        else:
            raise ValueError(f"{c}: survivorship {s_} has no gold aggregate")
        agg.append(f",\n                 {e} AS {c}")
        sel.append(f"g.{c}")
    return "".join(agg), "".join(f", {x}" for x in sel)


def connect(
    silver_glob: str | None = None,
    sources: dict[str, dict] | None = None,
    pins: dict | None = None,
    bronze_root: pathlib.Path | None = None,
    full_silver: dict[str, pa.Table] | None = None,
) -> duckdb.DuckDBPyConnection:
    """Load inputs and resolve; the connection holds every working table. `resolve` reads the matching silver (the
    committed silver: stage A of SPEC-MODEL 9.1); when `full_silver` is given ({source_id: table}, the full
    compatibility silver of a re-expressed source), `survive` reads it in place of that source's rows (SPEC-MODEL 10)."""
    sources = sources if sources is not None else config.sources()
    con = duckdb.connect()
    con.create_function("ama_id", ama_id, ["VARCHAR"], "VARCHAR")
    load_silver(con, silver_glob)
    load_sources(con, sources)
    load_xrefs(con, xref_specs(sources), bronze_root)
    resolve(con, pins if pins is not None else load_pins())
    if full_silver is None and silver_glob is None:
        full_silver = committed_full_silver()
    have = {
        r[0]
        for r in con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'silver'"
        ).fetchall()
    }
    for f in schema.SILVER_FULL:
        if f.name not in have:  # the model's columns: null for a source that is not re-expressed (unknown)
            con.execute(f'ALTER TABLE silver ADD COLUMN "{f.name}" {_duck_type(f.type)}')
    for sid, t in sorted((full_silver or {}).items()):
        con.register("_full", t)
        before = con.execute("SELECT count(*) FROM silver WHERE source_id = ?", [sid]).fetchall()[0][0]
        con.execute("DELETE FROM silver WHERE source_id = ?", [sid]).fetchall()
        con.execute(
            "INSERT INTO silver BY NAME SELECT * FROM _full WHERE lon IS NOT NULL AND lat IS NOT NULL"
        ).fetchall()
        con.unregister("_full")
        after = con.execute("SELECT count(*) FROM silver WHERE source_id = ?", [sid]).fetchall()[0][0]
        if after != before:
            raise ValueError(f"full silver of {sid}: {after} rows with coordinates, the matching silver has {before}")
    return con


def _duck_type(t: pa.DataType) -> str:
    return {
        pa.string(): "VARCHAR",
        pa.list_(pa.string()): "VARCHAR[]",
        pa.int32(): "INTEGER",
        pa.float64(): "DOUBLE",
        pa.float32(): "FLOAT",
        pa.bool_(): "BOOLEAN",
    }[t]


REEXPRESSED_SITE_SOURCES = (
    "au_qld_minocc",
    "au_qld_coal",
    "au_qld_minocc_db",
)  # site namespaces of the canonical model
FULL_SILVER = (
    "silver_full"  # data/silver_full/<source>/: the full compatibility silver, committed so gold rebuilds from git
)


def committed_full_silver() -> dict[str, pa.Table]:
    root = config.DATA / FULL_SILVER
    out = {}
    for d in sorted(p for p in root.iterdir() if p.is_dir()) if root.exists() else []:
        files = sorted(d.glob("*.parquet"))
        if files:
            out[d.name] = pa.concat_tables([pq.read_table(f) for f in files])
    return out


def full_silver_from_model() -> tuple[dict[str, pa.Table], dict]:
    """The full compatibility silver of each re-expressed site source, from the local canonical layer (`python -m
    ama.model`); empty when the canonical layer is not built here (gold then equals the stage-A build)."""
    if not (config.ROOT / "canonical" / "statements").exists():
        return {}, {}
    from .model import compat

    out, counts = {}, {}
    for sid in REEXPRESSED_SITE_SOURCES:
        files = sorted(config.silver_dir(sid).glob("*.parquet"))
        if not files:
            continue
        match = pa.concat_tables([pq.read_table(f) for f in files])
        out[sid], counts[sid] = compat.compat_full(match)
        d = config.DATA / FULL_SILVER / sid
        d.mkdir(parents=True, exist_ok=True)
        (d / "part-0.parquet").write_bytes(transform.to_parquet(out[sid]))
    from .model import goldcols

    bases = goldcols.used_bases()
    (config.DATA / FULL_SILVER / attributes.MODEL_BASES).write_text(
        json.dumps({str(k): bases[k] for k in sorted(bases)}, indent=1, sort_keys=True) + "\n"
    )
    return out, counts


def build(con: duckdb.DuckDBPyConnection | None = None) -> tuple[pa.Table, pa.Table]:
    return survive(con or connect())


# --------------------------------------------------------------------------- features (SPEC section 9)


def link_features(
    sites: pa.Table,
    members: pa.Table,
    sources: dict[str, dict] | None = None,
    silver_glob: str | None = None,
) -> pa.Table:
    """Gold features: every silver feature row (one row per feature, `schema.GOLD_FEATURES`) with its site.

    Link, in order: `ref`, the source's own site reference (catalogue `site_ref_source` names the site source;
    the reference is a native id of it, resolved through `members` to the gold site; any distance); `nearest`,
    the closest gold site position within FEATURE_LINK_M (ties: smaller `ama_id`); else `none` (ama_id null).
    A feature never creates, moves or retires a site: it reads the finished sites and members.
    Blocking is the 3 x 3 block of CELL_DEG cells around the feature, which covers 250 m at any latitude
    inside a catalogued country (a longitude cell is still over 250 m wide at 75 degrees)."""
    sources = sources if sources is not None else config.feature_sources()
    glob = silver_glob or str(config.DATA / "silver_features" / "*" / "*.parquet")
    con = duckdb.connect()
    con.create_function("ama_id", ama_id, ["VARCHAR"], "VARCHAR")
    con.execute(f"CREATE TABLE f AS SELECT * FROM read_parquet('{glob}')")
    con.register("g_in", sites.select(["ama_id", "lon", "lat"]))
    con.register("m_in", members.select(["ama_id", "site_uid"]))
    con.execute("CREATE TABLE g AS SELECT * FROM g_in")
    con.execute("CREATE TABLE m AS SELECT * FROM m_in")
    refs = sorted((sid, s["site_ref_source"]) for sid, s in sources.items() if s.get("site_ref_source"))
    con.execute("CREATE TABLE fsrc (source_id VARCHAR, ref_source VARCHAR)")
    if refs:
        con.executemany("INSERT INTO fsrc VALUES (?, ?)", refs)
    con.execute(
        f"""CREATE TABLE by_ref AS
            SELECT f.feature_uid, m.ama_id,
                   CASE WHEN f.lon IS NULL THEN NULL ELSE {haversine_sql("f", "g")} END AS dist_m
            FROM f JOIN fsrc USING (source_id)
            JOIN m ON m.site_uid = fsrc.ref_source || ':' || f.site_native_ref
            JOIN g ON g.ama_id = m.ama_id
            WHERE f.site_native_ref IS NOT NULL"""
    )
    con.execute(
        f"""CREATE TABLE fexp AS
            SELECT feature_uid, lon, lat, cy + dy AS ncy, cx + dx AS ncx
            FROM (SELECT feature_uid, lon, lat,
                         CAST(floor(lat / {CELL_DEG}) AS BIGINT) AS cy, CAST(floor(lon / {CELL_DEG}) AS BIGINT) AS cx
                  FROM f WHERE lon IS NOT NULL AND lat IS NOT NULL AND feature_uid NOT IN (SELECT feature_uid FROM by_ref))
            CROSS JOIN range(-1, 2) a(dy) CROSS JOIN range(-1, 2) b(dx)"""
    )
    con.execute(
        f"""CREATE TABLE gcell AS
            SELECT ama_id, lon, lat, CAST(floor(lat / {CELL_DEG}) AS BIGINT) AS cy, CAST(floor(lon / {CELL_DEG}) AS BIGINT) AS cx FROM g"""
    )
    con.execute(
        f"""CREATE TABLE nearest AS
            SELECT feature_uid, ama_id, dist_m FROM (
              SELECT feature_uid, ama_id, dist_m,
                     row_number() OVER (PARTITION BY feature_uid ORDER BY dist_m, ama_id) AS rn
              FROM (SELECT e.feature_uid, c.ama_id, {haversine_sql("e", "c")} AS dist_m
                    FROM fexp e JOIN gcell c ON c.cy = e.ncy AND c.cx = e.ncx)
              WHERE dist_m <= {FEATURE_LINK_M})
            WHERE rn = 1"""
    )
    out = con.sql(
        """SELECT f.feature_uid, f.source_id, f.native_id,
                  coalesce(r.ama_id, n.ama_id) AS ama_id,
                  CASE WHEN r.ama_id IS NOT NULL THEN 'ref' WHEN n.ama_id IS NOT NULL THEN 'nearest' ELSE 'none' END AS link_rule,
                  round(coalesce(r.dist_m, n.dist_m), 1) AS link_distance_m,
                  f.site_native_ref, f.feature_type, f.feature_type_raw, f.condition_raw, f.hazard_raw,
                  f.remediation_status, f.depth_m, f.depth_min_m, f.depth_max_m, f.lon, f.lat, f.coord_crs_src, f.country, f.admin1, f.licence,
                  """
        + ", ".join(f"f.{c}" for c in attributes.feature_passthrough())
        + """
           FROM f LEFT JOIN by_ref r USING (feature_uid) LEFT JOIN nearest n USING (feature_uid)
           ORDER BY f.feature_uid"""
    ).to_arrow_table()
    out = attributes.feature_link_companions(out, attributes.ref_bases(sources))
    return out.select(schema.GOLD_FEATURES.names).cast(schema.GOLD_FEATURES)


# --------------------------------------------------------------------------- writing


def _write(store: Store, uri: str, body: bytes) -> None:
    """Write only when the bytes differ, so an unchanged rebuild touches nothing."""
    if not (store.exists(uri) and store.etag(uri) == sha256_etag(body)):
        store.write(uri, body)


def regions(entries: list[dict]) -> dict:
    """The geography present in gold with English names from the catalogue
    (`catalog/countries.yaml`), so a reader needs no hard-coded list. `unplaced` counts a
    country's sites that have no region. A code without a catalogue name is an error."""
    cats = config.countries()
    countries: dict[str, dict] = {}
    regs: list[dict] = []
    for e in sorted(entries, key=lambda e: (e["country"] or "", e["admin1"] or "")):
        c, a = e["country"], e["admin1"]
        if c is None:
            continue  # sites outside every catalogued country have nothing to name
        if c not in cats:
            raise ValueError(f"country {c} is not in catalog/countries.yaml")
        row = countries.setdefault(c, {"code": c, "name": cats[c]["name"], "sites": 0, "unplaced": 0})
        row["sites"] += e["rows"]
        if a is None:
            row["unplaced"] += e["rows"]
            continue
        name = (cats[c].get("admin1") or {}).get(a)
        if name is None:
            raise ValueError(f"region {a} has no name under {c} in catalog/countries.yaml")
        regs.append({"code": a, "name": name, "country": c, "sites": e["rows"]})
    return {"countries": [countries[k] for k in sorted(countries)], "regions": regs}


def write_features(store: Store, features: pa.Table) -> list[dict]:
    """features/<country>/<admin1>.parquet, like sites (`_` for unknown); returns the index entries."""
    admin_col = pa.compute.fill_null(features["admin1"], "_")
    country_col = pa.compute.fill_null(features["country"], "_")
    keys = sorted(set(zip(country_col.to_pylist(), admin_col.to_pylist())))
    entries, keep = [], set()
    for country, admin1 in keys:
        mask = pa.compute.and_(pa.compute.equal(country_col, country), pa.compute.equal(admin_col, admin1))
        part = features.filter(mask)
        rel = f"features/{country}/{admin1}.parquet"
        _write(store, f"{GOLD}/{rel}", transform.to_parquet(part))
        keep.add(f"{GOLD}/{rel}")
        linked = part.num_rows - pa.compute.sum(pa.compute.equal(part["link_rule"], "none")).as_py()
        by_source = {}
        for sid, lon in zip(part["source_id"].to_pylist(), part["lon"].to_pylist()):
            row = by_source.setdefault(sid, {"source_id": sid, "rows": 0, "positions": 0})
            row["rows"] += 1
            row["positions"] += lon is not None
        for row in by_source.values():  # a map layer is drawn only where every opening has a position
            row["positions_complete"] = row["positions"] == row["rows"]
        entries.append(
            {
                "country": None if country == "_" else country,
                "admin1": None if admin1 == "_" else admin1,
                "path": rel,
                "rows": part.num_rows,
                "linked": linked,
                "positions": sum(r["positions"] for r in by_source.values()),
                "positions_complete": all(r["positions_complete"] for r in by_source.values()),
                "sources": [by_source[k] for k in sorted(by_source)],
            }
        )
    for stale in store.list(f"{GOLD}/features/"):
        if stale.uri.endswith(".parquet") and stale.uri not in keep:
            store.delete(stale.uri)
    return entries


def silver_tables() -> dict[tuple[str, str], pa.Table]:
    """Each source's committed silver (entity, source_id) -> table, for the coverage report."""
    out = {}
    for sid, src in sorted(config.all_sources().items()):
        files = sorted(config.silver_dir(sid).glob("*.parquet"))
        if files:
            out[(config.entity(src), sid)] = pa.concat_tables([pq.read_table(f) for f in files])
    return out


def write(sites: pa.Table, members: pa.Table, out: Store | pathlib.Path, features: pa.Table | None = None) -> dict:
    """Write the gold layer through the storage port (``ama://gold/...``).

    ``out`` is a Store, or a directory that becomes the ``gold`` layer (tests). `features`, when given, adds
    features/<country>/<admin1>.parquet and a `features` list to index.json (additive: nothing else changes).
    `attributes.json` (the registry), `basis.json` (every basis in use, from the catalogue) and `coverage.json`
    (counts by provenance and grade, from these tables and the committed silver) are written too and listed in
    index.json (docs/SPEC-UOD.md section 10).
    """
    store = local_layer("gold", out) if isinstance(out, pathlib.Path) else out
    # One sites file per country/region keeps every file small and lets a reader fetch one
    # region. index.json lists the files, because HTTP readers cannot glob.
    # Path is sites/<country>/<admin1>.parquet; `_` stands for unknown: a national source's
    # sites with no region yet are in sites/<country>/_.parquet, sites outside every
    # catalogued country in sites/_/_.parquet.
    keys = sorted(
        set(zip([c or "_" for c in sites["country"].to_pylist()], [a or "_" for a in sites["admin1"].to_pylist()]))
    )
    admin_col = pa.compute.fill_null(sites["admin1"], "_")
    country_col = pa.compute.fill_null(sites["country"], "_")
    index = {"schema_version": schema.SCHEMA_VERSION, "sites": [], "members": "site_members.parquet"}
    keep = set()
    for country, admin1 in keys:
        mask = pa.compute.and_(pa.compute.equal(country_col, country), pa.compute.equal(admin_col, admin1))
        part = sites.filter(mask)
        rel = f"sites/{country}/{admin1}.parquet"
        _write(store, f"{GOLD}/{rel}", transform.to_parquet(part))
        keep.add(f"{GOLD}/{rel}")
        legacy = sum(1 for v in part["is_legacy"].to_pylist() if v)
        index["sites"].append(
            {
                "country": None if country == "_" else country,
                "admin1": None if admin1 == "_" else admin1,
                "path": rel,
                "rows": part.num_rows,
                "legacy": legacy,
            }
        )
    for stale in store.list(f"{GOLD}/sites/"):
        if stale.uri.endswith(".parquet") and stale.uri not in keep:
            store.delete(stale.uri)
    if store.exists(f"{GOLD}/sites.parquet"):  # pre-v2 layout
        store.delete(f"{GOLD}/sites.parquet")
    _write(store, f"{GOLD}/site_members.parquet", transform.to_parquet(members))
    _write(
        store, f"{GOLD}/regions.json", (json.dumps(regions(index["sites"]), indent=2, sort_keys=True) + "\n").encode()
    )
    index["regions"] = "regions.json"
    index.update(_points(store, sites))
    if features is not None:
        index["features"] = write_features(store, features)
    docs = {
        "attributes": attributes.attributes_json(),
        "basis": attributes.basis_json(attributes.all_bases()),
        "coverage": attributes.coverage(sites, features, silver_tables()),
    }
    for key, doc in docs.items():
        _write(store, f"{GOLD}/{key}.json", (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode())
        index[key] = f"{key}.json"
    _write(store, f"{GOLD}/index.json", (json.dumps(index, indent=2, sort_keys=True) + "\n").encode())
    return index


def _points(store: Store, sites: pa.Table) -> dict:
    """Compact point files so a map can draw before any query engine has loaded.

    Only sites inside a catalogued country are included: a national source can list
    mines abroad, and those must not set the map's extent or the default view.
    Columns are parallel arrays sorted by ama_id; coordinates are rounded to 5 decimals
    (about a metre); `s` indexes into `status`, `r` into `regions`.
    """
    cols = {c: sites[c].to_pylist() for c in ("ama_id", "lon", "lat", "status", "country", "admin1", "is_legacy")}
    rows = sorted(
        (a, round(x, 5), round(y, 5), st, ad or co, leg)
        for a, x, y, st, co, ad, leg in zip(*cols.values())
        if co is not None
    )
    statuses = sorted({r[3] for r in rows})
    regions = sorted({r[4] for r in rows})
    out = {}
    for name, keep in (("legacy", lambda r: r[5]), ("all", lambda r: True)):
        sel = [r for r in rows if keep(r)]
        body = {
            "status": statuses,
            "regions": regions,
            "n": len(sel),
            "id": [r[0][4:] for r in sel],  # ama_id without the "AMA-" prefix
            "lon": [r[1] for r in sel],
            "lat": [r[2] for r in sel],
            "s": [statuses.index(r[3]) for r in sel],
            "r": [regions.index(r[4]) for r in sel],
        }
        _write(
            store,
            f"{GOLD}/points/{name}.json",
            (json.dumps(body, separators=(",", ":"), sort_keys=True) + "\n").encode(),
        )
        out[name] = {"path": f"points/{name}.json", "n": len(sel)}
    xs = [r[1] for r in rows]
    ys = [r[2] for r in rows]
    extent = [min(xs), min(ys), max(xs), max(ys)] if rows else None
    return {"points": out, "extent": extent}


# --------------------------------------------------------------------------- report

REPORT_SAMPLE = 50
ASSESSMENT_HEADING = "## Assessment"


def _md(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.3f}" if v < 10 else f"{v:,.0f}"
    if isinstance(v, int):
        return f"{v:,}"
    return str(v).replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[tuple]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(_md(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


def _stride(con, sql: str, n: int) -> list[tuple]:
    """Every k-th row of an ordered query, k = ceil(rows / n): a fixed, reproducible sample
    that spans the whole range rather than its easiest end."""
    rows = con.execute(sql).fetchall()
    k = max(1, math.ceil(len(rows) / n))
    return rows[::k][:n]


def render_report(con: duckdb.DuckDBPyConnection, sites: pa.Table, previous: str = "") -> str:
    """docs/resolution-report.md. Everything above the assessment is generated; the
    assessment section of the previous file (written by a person) is kept verbatim."""

    def q(sql: str) -> list[tuple]:
        return con.execute(sql).fetchall()

    con.register("_gold", sites)
    con.execute(
        """CREATE OR REPLACE TEMP VIEW mem AS
           SELECT m.*, s.source_id, p.regional, count(*) OVER (PARTITION BY m.anchor_site_uid) AS size
           FROM members m JOIN silver s USING (site_uid) JOIN src p USING (source_id)"""
    )
    pair_cols = """sa.name AS name_a, sa.source_id AS source_a, sb.name AS name_b, sb.source_id AS source_b,
                   CAST(round(c.dist_m) AS INTEGER) AS dist_m, round(c.sim, 3) AS sim"""
    join_names = "JOIN silver sa ON sa.site_uid = c.a JOIN silver sb ON sb.site_uid = c.b"
    out: list[str] = []
    w = out.append
    n_silver, n_sites = q("SELECT count(*) FROM silver")[0][0], sites.num_rows
    w("# Entity resolution report\n")
    w(
        "Generated by `uv run python -m ama.gold --report docs/resolution-report.md` from the committed "
        "silver layer; every figure and sample below is reproducible from the repository. The "
        "assessment at the end is written by hand.\n"
    )
    w(
        f"Silver rows with coordinates: **{n_silver:,}**. Gold sites after resolution: **{n_sites:,}** "
        f"({n_silver - n_sites:,} rows merged into another row's site).\n"
    )
    w(
        "Parameters (SPEC section 7 starting values, unchanged): candidate radius "
        f"{MAX_DIST_M:.0f} m on {CELL_DEG} degree cells; `name_geo` = "
        + " or ".join(
            f"similarity >= {s} within {d:.0f} m"
            + (" with a shared commodity code when both rows have codes" if c else "")
            for s, d, c in NAME_GEO_RULES
        )
        + f"; `name_exact` = identical normalised names of at least {NAME_EXACT_MIN_CHARS} characters within "
        f"{NAME_EXACT_MAX_M:.0f} m, one national and one regional row, regional side unique; qualifier tokens "
        f"{', '.join(QUALIFIER_TOKENS)} and digit runs; stop tokens {', '.join(NAME_STOP_TOKENS)}; Jaro-Winkler is "
        "DuckDB's `jaro_winkler_similarity`.\n"
    )

    w("## Clusters by size\n")
    w(_table(["members", "sites"], q("SELECT size, count(DISTINCT anchor_site_uid) FROM mem GROUP BY 1 ORDER BY 1")))
    w("\nMulti-member clusters by source combination:\n")
    w(
        _table(
            ["sources", "sites"],
            q(
                """SELECT combo, count(*) FROM (
             SELECT anchor_site_uid, array_to_string(list_sort(list(source_id)), ' + ') AS combo FROM mem WHERE size > 1 GROUP BY 1)
           GROUP BY 1 ORDER BY 2 DESC, 1"""
            ),
        )
    )

    w("\n## Edges by rule\n")
    w(
        "A candidate pair is two rows of different sources within the radius. An edge is a pair that "
        "meets a rule (one row per pair, its strongest rule); it is accepted unless the union would put two "
        "rows of one source, two different non-null regions, or a pinned split in one site. Only a pin "
        "overrides the source and region constraints.\n"
    )
    n_cand = q("SELECT count(*) FROM cand")[0][0]
    n_named = q("SELECT count(raw_sim) FROM cand")[0][0]
    w(f"Candidate pairs: {n_cand:,} ({n_cand - n_named:,} without a usable name on one side).\n")
    w(
        _table(
            ["rule", "edges", "accepted", "refused: same source", "refused: cross region", "refused: split"],
            q(
                """SELECT r, (SELECT count(*) FROM edges WHERE rule = r), (SELECT count(*) FROM accepted WHERE rule = r),
                  (SELECT count(*) FROM refused WHERE rule = r AND reason = 'same_source'),
                  (SELECT count(*) FROM refused WHERE rule = r AND reason = 'cross_region'),
                  (SELECT count(*) FROM refused WHERE rule = r AND reason = 'split')
           FROM (VALUES ('pin', 0), ('xref', 1), ('name_exact', 2), ('name_geo', 3)) t(r, k) ORDER BY k"""
            ),
        )
    )
    guarded = q(f"""SELECT count(*), count(*) FILTER (WHERE (a, b) NOT IN (SELECT (a, b) FROM edges)) FROM cand
                    WHERE {name_geo_condition("raw_sim")} AND NOT coalesce({name_geo_condition()}, false)""")[0]
    ex = q(
        "SELECT count(DISTINCT (a, b)), count(DISTINCT (a, b)) FILTER (WHERE NOT unique_side), count(DISTINCT nat_uid) FILTER (WHERE NOT unique_side) FROM exact"
    )[0]
    w(
        f"\nQualifier guard: {guarded[0]:,} candidate pairs would meet `name_geo` without the guard and do not "
        f"with it; {guarded[1]:,} of them meet no other rule either. `name_exact`: {ex[0]:,} national-regional "
        f"pairs share an identical name; {ex[1]:,} of them (for {ex[2]:,} national rows) are not edges because the "
        "regional source has more than one row with that name within range.\n"
    )
    w("\nAccepted `name_geo` edges by which branch they satisfy (an edge meeting both counts under the first):\n")
    s0, d0, _ = NAME_GEO_RULES[0]
    w(
        _table(
            ["branch", "accepted"],
            q(
                f"""SELECT CASE WHEN c.sim >= {s0} AND c.dist_m <= {d0} THEN 'similarity >= {s0}, <= {d0:.0f} m'
                        WHEN c.shared_commodity THEN 'similarity < {s0}, <= 100 m, shared commodity'
                        ELSE 'similarity < {s0}, <= 100 m, one row without codes' END, count(*)
            FROM accepted e JOIN cand c USING (a, b) WHERE e.rule = 'name_geo' GROUP BY 1 ORDER BY 1"""
            ),
        )
    )
    w("\nCandidate pairs (within the radius) and edges and accepted edges (any distance) by source pair:\n")
    w(
        _table(
            ["source a", "source b", "candidates", "sim >= 0.92", "0.85 to 0.92", "edges", "accepted"],
            q(
                """WITH sp AS (SELECT a, b, least(sa.source_id, sb.source_id) AS x, greatest(sa.source_id, sb.source_id) AS y
                       FROM (SELECT a, b FROM cand UNION SELECT a, b FROM edges) u
                       JOIN silver sa ON sa.site_uid = u.a JOIN silver sb ON sb.site_uid = u.b)
           SELECT x, y, count(c.a), count(*) FILTER (c.sim >= 0.92), count(*) FILTER (c.sim >= 0.85 AND c.sim < 0.92),
                  count(e.a), count(k.a)
           FROM sp LEFT JOIN cand c USING (a, b) LEFT JOIN edges e USING (a, b) LEFT JOIN accepted k USING (a, b)
           GROUP BY ALL ORDER BY 3 DESC, 1, 2"""
            ),
        )
    )
    w(
        "\nSimilarity of candidate pairs with the qualifier guard applied (0.05 bins; pairs whose qualifiers never agree are left out):\n"
    )
    w(
        _table(
            ["similarity from", "pairs", "of which <= 100 m"],
            q(
                "SELECT round(floor(sim * 20) / 20, 2), count(*), count(*) FILTER (dist_m <= 100) FROM cand WHERE sim IS NOT NULL GROUP BY 1 ORDER BY 1"
            ),
        )
    )

    w("\n## Sites per region, before and after\n")
    w(
        "Before = one site per silver row with coordinates (the previous resolver). After = gold. "
        "`_` is unknown: national-source rows with no region, and overseas rows with no country. "
        "A site anchored on a national source keeps a null region: placing it needs a boundary dataset, "
        "which is a follow-up.\n"
    )
    w(
        _table(
            ["country", "region", "before", "after", "change"],
            q(
                """WITH b AS (SELECT coalesce(country, '_') c, coalesce(admin1, '_') r, count(*) n FROM silver GROUP BY ALL),
                a AS (SELECT coalesce(country, '_') c, coalesce(admin1, '_') r, count(*) n FROM _gold GROUP BY ALL)
           SELECT c, r, coalesce(b.n, 0), coalesce(a.n, 0), coalesce(a.n, 0) - coalesce(b.n, 0)
           FROM b FULL JOIN a USING (c, r) ORDER BY c, r"""
            ),
        )
    )

    w("\n## National rows: merged into a regional row or not\n")
    nat = q(
        """WITH n AS (SELECT * FROM mem WHERE NOT regional),
                c AS (SELECT a AS u, b AS o, dist_m, sim FROM cand UNION ALL SELECT b, a, dist_m, sim FROM cand),
                best AS (SELECT n.site_uid, count(c.o) AS k FROM n LEFT JOIN c ON c.u = n.site_uid GROUP BY 1)
           SELECT n.source_id,
                  count(*),
                  count(*) FILTER (n.size > 1 AND n.anchor_site_uid <> n.site_uid),
                  count(*) FILTER (n.size = 1),
                  count(*) FILTER (n.size = 1 AND s.country IS NULL),
                  count(*) FILTER (n.size = 1 AND s.country IS NOT NULL AND best.k = 0),
                  count(*) FILTER (n.size = 1 AND best.k > 0 AND n.site_uid NOT IN (SELECT a FROM refused UNION SELECT b FROM refused)),
                  count(*) FILTER (n.size = 1 AND n.site_uid IN (SELECT a FROM refused UNION SELECT b FROM refused))
           FROM n JOIN silver s USING (site_uid) JOIN best USING (site_uid) GROUP BY 1 ORDER BY 1"""
    )
    w(
        _table(
            [
                "national source",
                "rows",
                "merged into a regional row",
                "not merged",
                "of which: no country (overseas)",
                f"no other source within {MAX_DIST_M:.0f} m",
                "candidates, none met a rule",
                "met a rule, refused (source, region or split)",
            ],
            nat,
        )
    )
    w(
        "\nNot-merged national rows that do have a regional row with a similar name further away "
        "(diagnostic only: a 5 km search, not used for merging). Counts are rows, by the distance of "
        "the nearest such regional row:\n"
    )
    near_pairs(con, "_far", 5000.0, where="TRUE")
    score_pairs(con, "_far", "_farc")
    w(
        _table(
            [
                "national source",
                "nearest sim >= 0.92 at 0.5-1 km",
                "1-2 km",
                "2-5 km",
                "nearest sim >= 0.99 at 0.5-1 km",
                "1-2 km",
                "2-5 km",
                "no regional row within 5 km",
            ],
            q(
                f"""WITH solo AS (SELECT site_uid, source_id FROM mem WHERE NOT regional AND size = 1),
                c AS (SELECT a AS u, b AS o, dist_m, sim FROM _farc UNION ALL SELECT b, a, dist_m, sim FROM _farc),
                cr AS (SELECT c.* FROM c JOIN silver so ON so.site_uid = c.o JOIN src p ON p.source_id = so.source_id WHERE p.regional),
                best AS (SELECT solo.source_id, solo.site_uid,
                                min(dist_m) FILTER (sim >= 0.92) AS d92, min(dist_m) FILTER (sim >= 0.99) AS d99, count(cr.o) AS k
                         FROM solo LEFT JOIN cr ON cr.u = solo.site_uid GROUP BY 1, 2)
           SELECT source_id,
                  count(*) FILTER (d92 > {MAX_DIST_M} AND d92 <= 1000), count(*) FILTER (d92 > 1000 AND d92 <= 2000), count(*) FILTER (d92 > 2000),
                  count(*) FILTER (d99 > {MAX_DIST_M} AND d99 <= 1000), count(*) FILTER (d99 > 1000 AND d99 <= 2000), count(*) FILTER (d99 > 2000),
                  count(*) FILTER (k = 0)
           FROM best GROUP BY 1 ORDER BY 1"""
            ),
        )
    )
    con.execute("DROP TABLE _far; DROP TABLE _farc")

    w("\n## Status disagreements inside merged sites\n")
    w(
        "Pairs of (anchor, other member) whose statuses are both known and differ. The anchor's status "
        "wins; a large or implausible cell (an operating state row merged with a historic federal row) "
        "points at a wrong merge or a stale source.\n"
    )
    w(
        _table(
            ["anchor source", "anchor status", "member source", "member status", "pairs"],
            q(
                """SELECT sa.source_id, sa.status, sm.source_id, sm.status, count(*)
           FROM mem m JOIN silver sa ON sa.site_uid = m.anchor_site_uid JOIN silver sm ON sm.site_uid = m.site_uid
           WHERE m.site_uid <> m.anchor_site_uid AND sa.status <> 'UNKNOWN' AND sm.status <> 'UNKNOWN' AND sa.status <> sm.status
           GROUP BY ALL ORDER BY 5 DESC, 1, 2, 3, 4"""
            ),
        )
    )
    agree = q(
        """SELECT count(*) FILTER (sa.status = sm.status), count(*) FILTER (sa.status <> 'UNKNOWN' AND sm.status <> 'UNKNOWN')
           FROM mem m JOIN silver sa ON sa.site_uid = m.anchor_site_uid JOIN silver sm ON sm.site_uid = m.site_uid
           WHERE m.site_uid <> m.anchor_site_uid"""
    )[0]
    w(f"\nOf {agree[1]:,} merged pairs with both statuses known, {agree[0]:,} agree exactly.\n")

    w("\n## Stability of existing ids\n")
    lost = q(
        """SELECT m.site_uid, m.anchor_site_uid, m.match_rule, round(m.match_score, 3)
           FROM mem m WHERE m.regional AND m.site_uid <> m.anchor_site_uid ORDER BY m.site_uid"""
    )
    n_reg = q("SELECT count(*) FROM mem WHERE regional")[0][0]
    head = (
        f"Before this resolver every row was its own anchor, so every regional row's `ama_id` was "
        f"`ama_id(site_uid)`. After it, {n_reg - len(lost):,} of {n_reg:,} regional rows are still anchors, "
        "so their ids are unchanged."
    )
    if lost:
        w(
            head + f" {len(lost)} regional rows were absorbed into a site anchored on another regional row of lower "
            "priority number (only a pin can do this); their old ids no longer exist, and `site_members` maps "
            "each to its new site:\n"
        )
        w(_table(["absorbed row", "now in the site anchored on", "rule", "score"], lost))
    else:
        w(
            head + " No regional row is in another regional row's site: the cross-region guard allows that "
            "only through a pin.\n"
        )

    w(f"\n## Review sample: {REPORT_SAMPLE} matched pairs\n")
    w(
        f"Rule: accepted edges ordered by (site_uid a, site_uid b), every k-th row with k = ceil(edges / {REPORT_SAMPLE}).\n"
    )
    w(
        _table(
            ["name a", "source a", "name b", "source b", "distance m", "similarity", "rule"],
            _stride(
                con,
                f"SELECT {pair_cols}, c.rule FROM (SELECT e.a, e.b, e.rule, e.dist_m, k.sim FROM accepted e LEFT JOIN cand k USING (a, b)) c "
                f"{join_names} ORDER BY c.a, c.b",
                REPORT_SAMPLE,
            ),
        )
    )
    n1 = REPORT_SAMPLE // 3
    n2 = REPORT_SAMPLE // 3
    n3 = REPORT_SAMPLE - n1 - n2
    w(f"\n## Review sample: {REPORT_SAMPLE} near misses\n")
    w(
        f"Rule: {n1} refused edges (any reason), then {n2} candidate pairs stopped only by the qualifier guard "
        f"(similarity shown without the guard), then {n3} candidate pairs with similarity >= 0.80 that met no "
        "rule; each list ordered by (site_uid a, site_uid b) and sampled every k-th row as above. A row of a "
        "refused edge has usually merged with a better-scoring row of the same source instead.\n"
    )
    w(
        _table(
            ["name a", "source a", "name b", "source b", "distance m", "similarity", "why not"],
            _stride(
                con,
                f"SELECT {pair_cols}, 'refused: ' || replace(c.reason, '_', ' ') || ' (' || c.rule || ')' "
                f"FROM (SELECT r.a, r.b, r.rule, r.reason, r.dist_m, k.sim FROM refused r LEFT JOIN cand k USING (a, b)) c "
                f"{join_names} ORDER BY c.a, c.b",
                n1,
            )
            + _stride(
                con,
                f"SELECT {pair_cols.replace('c.sim', 'c.raw_sim')}, 'qualifier guard' FROM cand c {join_names} "
                f"WHERE {name_geo_condition('c.raw_sim')} AND NOT coalesce({name_geo_condition('c.sim')}, false) "
                "AND (c.a, c.b) NOT IN (SELECT (a, b) FROM edges) ORDER BY c.a, c.b",
                n2,
            )
            + _stride(
                con,
                f"SELECT {pair_cols}, 'below threshold' FROM cand c {join_names} "
                f"WHERE c.sim >= 0.80 AND (c.a, c.b) NOT IN (SELECT (a, b) FROM edges) "
                f"AND NOT coalesce({name_geo_condition('c.raw_sim')}, false) ORDER BY c.a, c.b",
                n3,
            ),
        )
    )
    con.unregister("_gold")
    body = "\n".join(out) + "\n"
    keep = previous.find(ASSESSMENT_HEADING)
    assessment = previous[keep:] if keep >= 0 else f"{ASSESSMENT_HEADING}\n\nNot written yet.\n"
    return body + "\n" + assessment


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    report_path = None
    if argv[:1] == ["--report"] and len(argv) == 2:
        report_path = pathlib.Path(argv[1])
    elif argv:
        print("usage: python -m ama.gold [--report PATH]", file=sys.stderr)
        return 2
    full, counts = full_silver_from_model()
    con = connect(full_silver=full or None)
    for sid, c in counts.items():
        print(f"gold: full silver {sid}: " + " ".join(f"{k}={v}" for k, v in c.items()))
    sites, members = survive(con)
    ids = sites["ama_id"].to_pylist()
    if sites["ama_id"].null_count or len(set(ids)) != len(ids):
        print("gold: ama_id is not unique", file=sys.stderr)
        return 1
    sources = config.feature_sources()
    features = (
        link_features(sites, members, sources)
        if sources and list((config.DATA / "silver_features").glob("*/*.parquet"))
        else None
    )
    index = write(sites, members, open_store(), features)
    rules = dict(con.execute("SELECT rule, count(*) FROM accepted GROUP BY 1 ORDER BY 1").fetchall())
    print(
        f"gold: sites={sites.num_rows} legacy={sum(i['legacy'] for i in index['sites'])} members={members.num_rows} "
        f"merged_edges={sum(rules.values())} " + " ".join(f"{k}={v}" for k, v in rules.items())
    )
    if features is not None:
        by = dict(duckdb.sql("SELECT link_rule, count(*) FROM features GROUP BY 1 ORDER BY 1").fetchall())
        print(f"gold: features={features.num_rows} " + " ".join(f"{k}={v}" for k, v in by.items()))
    if report_path:
        previous = report_path.read_text() if report_path.exists() else ""
        report_path.write_text(render_report(con, sites, previous))
        print(f"gold: wrote {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
