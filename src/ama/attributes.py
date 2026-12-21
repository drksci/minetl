"""The attribute registry and the value-model companions (docs/SPEC-UOD.md sections 3 to 6, 10).

    python -m ama.attributes     # add companions to the committed silver files when raw/ is not at hand

`catalog/ontology/attributes.yaml` declares every column; this module reads it and
- names the companion columns of every attribute (`<id>__provenance`, `__confidence`, `__basis`, and for gold
  sites `__member`, and `__note` where the attribute declares `note_kinds`),
- writes them for silver rows (`add_companions`) and for gold sites and features,
- builds `basis.json` and `coverage.json`.

Pure functions over tables and mappings; deterministic (no clock, no randomness, sorted iteration).
"""

from __future__ import annotations

import functools
import hashlib
import json
import pathlib
import sys
from collections import Counter

import pyarrow as pa
import yaml

from . import config, values

NUMERIC = ("number", "count", "year")
PROV, CONF, BASIS, MEMBER, NOTE = "__provenance", "__confidence", "__basis", "__member", "__note"


@functools.lru_cache(maxsize=None)
def _load(name: str) -> dict:
    return yaml.safe_load((config.CATALOG / "ontology" / f"{name}.yaml").read_text())


@functools.lru_cache(maxsize=None)
def _model_registry() -> dict:
    return yaml.safe_load((config.CATALOG / "model" / "attributes.yaml").read_text())


GOLD_OMIT_REASONS = {"view", "display_only", "relation", "record", "withheld", "flagged"}


def model_gold(entity: str = "site") -> list[dict]:
    """The canonical model's attributes (catalog/model/attributes.yaml) that declare `gold:` (SPEC-MODEL 9.2): each
    one becomes a gold column or names why it is not one (`omit:` view, display_only, relation, record, withheld,
    flagged). Existing attributes are declared in catalog/ontology/attributes.yaml and are not repeated here."""
    return [
        a for a in _model_registry()["attributes"] if a["entity"] == entity and "gold" in a and not a.get("existing")
    ]


def _model_entry(a: dict) -> dict:
    g = a["gold"]
    e = {
        "id": g.get("column", a["id"]),
        "entity": a["entity"],
        "label": g["label"],
        "type": g["type"],
        "tables": ["gold"],
        "survivorship": g.get("survivorship")
        or ("union" if g["type"] in ("terms", "texts") else a.get("survivorship") or "first_known"),
        "model_attribute": a["id"],
    }
    vocab = a.get("vocabulary")
    if vocab and " " not in vocab and "," not in vocab:
        e["vocabulary"] = vocab
    for k in ("unit", "unknown_value", "note_kinds", "note"):
        if k in g:
            e[k] = g[k]
    if g.get("derivation") or a.get("derivation"):
        e["derivations"] = [g.get("derivation") or a.get("derivation")]
    facet = g.get("facet", a.get("facet"))
    if facet:
        e["facet"] = facet
    if g.get("search", a.get("search")):
        e["search"] = True
    return e


def registry() -> dict:
    """catalog/ontology/attributes.yaml, then the model's gold columns (model_gold) appended in their declared order."""
    return _registry()


@functools.lru_cache(maxsize=None)
def _registry() -> dict:
    base = _load("attributes")
    extra = [_model_entry(a) for a in model_gold() if "omit" not in a["gold"]]
    return {**base, "attributes": list(base["attributes"]) + extra}


def rules() -> dict[str, dict]:
    return {r["id"]: r for r in _load("derivations")["rules"]}


def fingerprint() -> str:
    """Identity of the registry and the rules, so the pipeline re-runs a bucket when either changes."""
    text = "".join((config.CATALOG / "ontology" / f"{n}.yaml").read_text() for n in ("attributes", "derivations"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def entries(entity: str, table: str, role: str | None = None) -> list[dict]:
    """Registry entries of an entity that exist in a table ("silver" or "gold"), in declared order."""
    return [
        a
        for a in registry()["attributes"]
        if a["entity"] == entity and table in a["tables"] and (role is None or a.get("role", "attribute") == role)
    ]


def attributes(entity: str, table: str) -> list[dict]:
    return entries(entity, table, "attribute")


def columns(a: dict) -> list[str]:
    return a.get("columns") or [a["id"]]


def value_columns(a: dict) -> list[str]:
    return a.get("value_columns") or columns(a)


def base_columns(entity: str, table: str) -> list[str]:
    """Every declared non-companion column of a table (attributes' columns and bookkeeping columns)."""
    return [c for a in entries(entity, table) for c in columns(a)]


def companion_names(a: dict, entity: str, table: str) -> list[str]:
    n = [a["id"] + PROV, a["id"] + CONF, a["id"] + BASIS]
    if entity == "site" and table == "gold":
        n.append(a["id"] + MEMBER)
    if a.get("note_kinds"):
        n.append(a["id"] + NOTE)
    return n


def companion_fields(entity: str, table: str) -> list[pa.Field]:
    out = []
    for a in attributes(entity, table):
        for name in companion_names(a, entity, table):
            t = pa.float32() if name.endswith(CONF) else pa.int32() if name.endswith(BASIS) else pa.string()
            out.append(pa.field(name, t))
    return out


def all_companions(entity: str, table: str) -> list[str]:
    return [f.name for f in companion_fields(entity, table)]


# --------------------------------------------------------------------------- what is known


def is_known(a: dict, row: dict) -> bool:
    """A value is known when its value columns hold something: not null, not an empty list, not the stated UNKNOWN."""
    vals = [row.get(c) for c in value_columns(a)]
    if a["type"] in ("texts", "terms"):
        return bool(vals[0])
    if any(v is None for v in vals):
        return False
    return a.get("unknown_value") is None or vals[0] != a["unknown_value"]


# --------------------------------------------------------------------------- bases


def _from(spec: dict) -> list[str]:
    f = spec["from"]
    return list(f) if isinstance(f, list) else [f]


def resolve(source_id: str, entity: str, mapping: dict) -> dict[str, tuple[float, dict]]:
    """attribute id -> (confidence, basis entry) for the values a source's mapping states, plus
    `admin1:reported` (a national source's own state column) and `site_link:ref` (a feature's own site reference)."""
    fields, consts, version = mapping.get("fields", {}), mapping.get("constants", {}), mapping.get("mapping_version")

    def one(attr: str, cols: list[str]) -> tuple[float, dict] | None:
        names, confs = [], []
        for c in cols:
            if (
                c in fields and fields[c].get("op") == "parse"
            ):  # read out of text by a registered rule: derived, basis is the rule
                return fields[c].get("confidence", 1.0), rule_basis(fields[c]["rule"])
            if c in fields:
                names += _from(fields[c])
                confs.append(fields[c].get("confidence", 1.0))
            elif c in consts:
                names.append(f"constants.{c}")
                confs.append(1.0)
            else:
                return None
        return min(confs), {
            "kind": "source",
            "source_id": source_id,
            "attribute": attr,
            "mapping_version": version,
            "fields": list(dict.fromkeys(names)),
        }

    out: dict[str, tuple[float, dict]] = {}
    for a in attributes(entity, "silver"):
        if a.get("catalogue"):
            out[a["id"]] = (
                1.0,
                {"kind": "catalogue", "source_id": source_id, "attribute": a["id"], "fields": [a["id"]]},
            )
            if a.get("reported_column") and (r := one(a["id"], [a["reported_column"]])):
                out[a["id"] + ":reported"] = r
        elif r := one(a["id"], value_columns(a)):
            out[a["id"]] = r
    if entity == "feature" and (r := one("site_link", ["site_native_ref"])):
        out["site_link:ref"] = r
    return out


def rule_basis(rule_id: str) -> dict:
    return {"kind": "rule", "rule_id": rule_id, "version": rules()[rule_id]["version"]}


def all_bases(sources: dict[str, dict] | None = None, mappings: dict[str, dict] | None = None) -> dict[int, dict]:
    """Every basis in use, from the catalogue and the registry alone: key -> entry (with its analysis_id)."""
    sources = sources if sources is not None else config.all_sources()
    entries_: list[dict] = [values.UNKNOWN_BASIS] + [rule_basis(r) for r in sorted(rules())] + model_bases()
    for sid in sorted(sources):
        mapping = (mappings or {}).get(sid) or config.mapping(sid)
        for _, entry in resolve(sid, config.entity(sources[sid]), mapping).values():
            entries_.append(entry)
    out: dict[int, dict] = {}
    for e in entries_:
        k = values.basis_key(e)
        if k in out and out[k] != e:
            raise ValueError(f"basis key collision: {out[k]} and {e}")
        out[k] = e
    return out


MODEL_BASES = "bases.json"  # data/silver_full/bases.json: the mapping lines and rules the model's gold values rest on


def model_bases() -> list[dict]:
    """Basis entries of the canonical model's statements that full-silver values rest on (written with the full silver,
    committed so basis.json rebuilds from git)."""
    p = config.DATA / "silver_full" / MODEL_BASES
    return list(json.loads(p.read_text()).values()) if p.exists() else []


def basis_json(bases: dict[int, dict]) -> dict:
    return {
        "version": 1,
        "bases": {str(k): {**bases[k], "analysis_id": values.analysis_id(bases[k])} for k in sorted(bases)},
    }


def attributes_json() -> dict:
    return {
        "version": registry()["version"],
        "attributes": registry()["attributes"],
        "derivations": _load("derivations")["rules"],
    }


# --------------------------------------------------------------------------- silver


def _array(vals: list, name: str) -> pa.Array:
    t = pa.float32() if name.endswith(CONF) else pa.int32() if name.endswith(BASIS) else pa.string()
    return pa.array(vals, type=t)


def _note(a: dict, row: dict) -> str | None:
    if "accuracy_m" in a.get("note_kinds", ()) and row.get("coord_accuracy_m") is not None:
        return f"accuracy_m={row['coord_accuracy_m']:g}"
    return None


def parse_lines(mapping: dict) -> dict[str, dict]:
    """The mapping lines that derive a value from text with a registered rule, by attribute id."""
    return {k: v for k, v in mapping.get("fields", {}).items() if v.get("op") == "parse"}


def add_companions(
    table: pa.Table, entity: str, source_id: str, mapping: dict, notes: dict[str, list] | None = None
) -> pa.Table:
    """Silver: a stated value is `source` with the mapping line's confidence and a basis naming its fields; a value a
    rule read out of text (`op: parse`) is `derived`, its confidence the rule's reliability times the line's confidence
    times the line's multiplier for the qualifier the text carried; anything else is `unknown` with confidence 0.
    `table` holds the base columns only (companions already present are replaced). `notes[attr]` is each row's qualifier
    for a parsed attribute (at_least, at_most, approx, range or None); where it is not given, the qualifier already in the
    table's `__note` column is kept, so a silver file's companions stay a function of the file."""
    kept = {
        a["id"]: table[a["id"] + NOTE].to_pylist()
        for a in attributes(entity, "silver")
        if a["id"] + NOTE in table.column_names
    }
    table = table.select([c for c in table.column_names if "__" not in c])  # drop companions already there
    attrs = attributes(entity, "silver")
    need = sorted({c for a in attrs for c in value_columns(a)} | ({"coord_accuracy_m"} & set(table.column_names)))
    rows = table.select(need).to_pylist()
    bases = resolve(source_id, entity, mapping)
    parsed = parse_lines(mapping)
    unknown_key = values.basis_key(values.UNKNOWN_BASIS)
    keyed = {k: (c, values.basis_key(e)) for k, (c, e) in bases.items()}
    out = table
    for a in attrs:
        got = keyed.get(a["id"])
        line = parsed.get(a["id"])
        qual = (notes or {}).get(a["id"]) or kept.get(a["id"]) or [None] * len(rows)
        prov, conf, basis, note = [], [], [], []
        for r, ql in zip(rows, qual):
            if is_known(a, r):
                if got is None:
                    raise ValueError(f"{source_id}: {a['id']} has a value but its mapping states none")
                if line:
                    mult = (line.get("qualifiers") or {}).get(ql, 1.0) if ql else 1.0
                    prov.append(values.DERIVED)
                    conf.append(values.derived_confidence(rules()[line["rule"]]["reliability"], [got[0] * mult]))
                    note.append(ql)
                else:
                    prov.append(values.SOURCE)
                    conf.append(got[0])
                    note.append(_note(a, r))
                basis.append(got[1])
            else:
                prov.append(values.UNKNOWN)
                conf.append(0.0)
                basis.append(unknown_key)
                note.append(None)
        cols = {a["id"] + PROV: prov, a["id"] + CONF: [values.q(c) for c in conf], a["id"] + BASIS: basis}
        if a.get("note_kinds"):
            cols[a["id"] + NOTE] = note
        for name in companion_names(a, entity, "silver"):
            out = out.append_column(name, _array(cols[name], name))
    return out


# --------------------------------------------------------------------------- gold sites


def _key(a: dict, row: dict):
    v = [row.get(c) for c in value_columns(a)]
    return tuple(tuple(x) if isinstance(x, list) else x for x in v)


def _comp(a: dict, m: dict) -> tuple[str, float, int]:
    """A member's own provenance, confidence and basis for an attribute (unknown when its silver carries none)."""
    p = m.get(a["id"] + PROV)
    if p is None:
        return values.UNKNOWN, 0.0, values.basis_key(values.UNKNOWN_BASIS)
    return p, float(m[a["id"] + CONF]), m[a["id"] + BASIS]


def site_companions(
    sites: pa.Table,
    members: list[dict],
    derived_from: dict[str, list[str]] | None = None,
    reported: dict[str, tuple[float, int]] | None = None,
) -> pa.Table:
    """Gold sites: for each attribute the member whose value survived, its provenance, a confidence corroborated across
    independent sources where several members state the same value (SPEC-UOD 4.3, 5.3), and a note where the attribute
    declares one. `members` are the sites' silver rows (with their companions) plus `anchor` (the site's anchor_site_uid)
    and `priority`; `reported[source_id]` is the (confidence, basis key) of a source's own state column."""
    by_anchor: dict[str, list[dict]] = {}
    for m in members:
        by_anchor.setdefault(m["anchor"], []).append(m)
    for ms in by_anchor.values():
        ms.sort(key=lambda m: (m["priority"], m["site_uid"]))
    attrs = attributes("site", "gold")
    rule = {a["id"]: rules()[a["derivations"][0]] for a in attrs if a.get("derivations")}
    unknown_key = values.basis_key(values.UNKNOWN_BASIS)
    cols: dict[str, list] = {n: [] for n in all_companions("site", "gold")}
    base = {c: sites[c].to_pylist() for c in sites.column_names}
    for i, uid in enumerate(base["anchor_site_uid"]):
        ms = by_anchor[uid]
        site = {c: base[c][i] for c in base}
        done: dict[str, tuple] = {}
        for a in attrs:
            s = a["survivorship"]
            res = (values.UNKNOWN, 0.0, unknown_key, None, None)
            if s in ("first_known", "union", "min", "max"):
                cands = [m for m in ms if is_known(a, m)]
                col = a["id"]
                if s == "union":
                    expect = sorted({x for m in cands for x in m[col]})
                    got = site[col]
                else:
                    got = site[col]
                    expect = (
                        None
                        if not cands
                        else cands[0][col]
                        if s == "first_known"
                        else min(m[col] for m in cands)
                        if s == "min"
                        else max(m[col] for m in cands)
                        if a["type"] in NUMERIC
                        else any(m[col] for m in cands)
                    )
                    if expect is None and a.get("unknown_value"):
                        expect = a["unknown_value"]
                if got != expect:
                    raise AssertionError(f"{uid}: gold {col} {got!r} is not what its members give ({expect!r})")
                if not cands:
                    pass
                elif s == "first_known":
                    top = cands[0]
                    p, _, b = _comp(a, top)
                    same = [m for m in cands if _key(a, m) == _key(a, top)]
                    c = values.corroborate(
                        values.independent([(m["source_id"], _comp(a, m)[1]) for m in same], derived_from)
                    )
                    note = None
                    if "disagreement" in a.get("note_kinds", ()):
                        other = sorted({m["source_id"] for m in cands if _key(a, m) != _key(a, top)})
                        note = ("differs in " + ",".join(other)) if other else None
                    res = (p, c, b, top["site_uid"], note)
                elif s == "union":
                    best = values.strongest(_comp(a, m)[0] for m in cands)
                    pick = max(
                        (m for m in cands if _comp(a, m)[0] == best), key=lambda m: _comp(a, m)[1]
                    )  # first of the highest
                    res = (best, _comp(a, pick)[1], _comp(a, pick)[2], pick["site_uid"], None)
                elif s == "min":
                    top = min(cands, key=lambda m: m[col])  # the first member holding the minimum
                    res = (*_comp(a, top), top["site_uid"], None)
                elif a["type"] in NUMERIC:
                    top = max(cands, key=lambda m: m[col])  # the first member holding the greatest value
                    res = (
                        *_comp(a, top),
                        top["site_uid"],
                        top.get(a["id"] + NOTE),
                    )  # its own qualifier travels with it
                else:
                    top = next((m for m in cands if m[col]), cands[0])  # a True beats a False
                    res = (*_comp(a, top), top["site_uid"], None)
            elif s == "anchor":
                anchor = next(m for m in ms if m["site_uid"] == uid)
                if (
                    a.get("reported_column")
                    and anchor.get(a["id"]) is None
                    and anchor.get(a["reported_column"]) is not None
                ):
                    c, b = (reported or {}).get(anchor["source_id"], (0.0, unknown_key))
                    res = (values.SOURCE, c, b, anchor["site_uid"], None)
                elif site.get(columns(a)[0]) is not None and all(site.get(c) is not None for c in value_columns(a)):
                    res = (*_comp(a, anchor), anchor["site_uid"], _note(a, site))
            elif s == "derived_at_gold" and a["type"] != "flag" and site.get(a["id"]) is None:
                pass  # nothing to derive from (e.g. no discovery year for an era): unknown
            elif s == "derived_at_gold":
                r = rule[a["id"]]
                src = done[r["inputs"][0]]  # a single input: status
                res = (
                    values.DERIVED,
                    values.derived_confidence(r["reliability"], [src[1]]),
                    values.basis_key(rule_basis(r["id"])),
                    src[3],
                    None,
                )
            done[a["id"]] = res
            p, c, b, mem, note = res
            cols[a["id"] + PROV].append(p)
            cols[a["id"] + CONF].append(values.q(c))
            cols[a["id"] + BASIS].append(b)
            cols[a["id"] + MEMBER].append(mem)
            if a.get("note_kinds"):
                cols[a["id"] + NOTE].append(note)
    out = sites
    for f in companion_fields("site", "gold"):
        out = out.append_column(f, _array(cols[f.name], f.name))
    return out


# --------------------------------------------------------------------------- gold features


def feature_passthrough() -> list[str]:
    """Companion columns a gold feature takes unchanged from its silver row (every attribute but the site link)."""
    return [
        n
        for a in attributes("feature", "gold")
        if a["id"] != "site_link"
        for n in companion_names(a, "feature", "gold")
    ]


def feature_link_companions(features: pa.Table, ref_basis: dict[str, tuple[float, int]] | None = None) -> pa.Table:
    """Gold features: the link to a site as an observation. `ref` is `source` (the publisher's own reference, with its
    mapping confidence); `nearest` is `derived` by `site_from_nearest_position`, falling with distance; `none` is `unknown`."""
    r = rules()["site_from_nearest_position"]
    p = r["params"]
    nearest = values.basis_key(rule_basis(r["id"]))
    unknown_key = values.basis_key(values.UNKNOWN_BASIS)
    rows = features.select(["source_id", "link_rule", "link_distance_m", "position" + CONF]).to_pylist()
    prov, conf, basis = [], [], []
    for x in rows:
        if x["link_rule"] == "ref":
            c, b = (ref_basis or {}).get(x["source_id"], (0.0, unknown_key))
            prov.append(values.SOURCE)
            conf.append(values.q(c))
            basis.append(b)
        elif x["link_rule"] == "nearest":
            d = x["link_distance_m"] or 0.0
            rel = r["reliability"] * (1 - p["falloff_at_max"] * min(d, p["max_distance_m"]) / p["max_distance_m"])
            prov.append(values.DERIVED)
            conf.append(values.derived_confidence(rel, [x["position" + CONF] or 0.0]))
            basis.append(nearest)
        else:
            prov.append(values.UNKNOWN)
            conf.append(0.0)
            basis.append(unknown_key)
    out = features
    for name, vals in (("site_link" + PROV, prov), ("site_link" + CONF, conf), ("site_link" + BASIS, basis)):
        out = out.append_column(name, _array(vals, name))
    return out


def ref_bases(sources: dict[str, dict], mappings: dict[str, dict] | None = None) -> dict[str, tuple[float, int]]:
    """Per feature source, the confidence and basis key of its own site reference."""
    out = {}
    for sid, s in sorted(sources.items()):
        try:
            m = (mappings or {}).get(sid) or config.mapping(sid)
        except FileNotFoundError:
            continue
        if r := resolve(sid, config.entity(s), m).get("site_link:ref"):
            out[sid] = (r[0], values.basis_key(r[1]))
    return out


def reported_bases(sources: dict[str, dict], mappings: dict[str, dict] | None = None) -> dict[str, tuple[float, int]]:
    """Per site source, the confidence and basis key of its own state column (`admin1_reported`)."""
    out = {}
    for sid, s in sorted(sources.items()):
        try:
            m = (mappings or {}).get(sid) or config.mapping(sid)
        except FileNotFoundError:
            continue
        if r := resolve(sid, "site", m).get("admin1:reported"):
            out[sid] = (r[0], values.basis_key(r[1]))
    return out


# --------------------------------------------------------------------------- coverage


def cell(prov: list[str], conf: list[float]) -> dict:
    """Counts by provenance code, and by confidence grade over the values that state something."""
    pc = Counter(prov)
    gc = Counter(values.grade(c) for p, c in zip(prov, conf) if p in values.KNOWN)
    return {
        "n": len(prov),
        "provenance": {k: pc[k] for k in values.PROVENANCE if pc[k]},
        "grade": {k: gc[k] for k in values.GRADES if gc[k]},
    }


def table_coverage(t: pa.Table, entity: str, table: str) -> dict[str, dict]:
    return {
        a["id"]: cell(t[a["id"] + PROV].to_pylist(), t[a["id"] + CONF].to_pylist()) for a in attributes(entity, table)
    }


def region_key(country: str | None, admin1: str | None) -> str:
    return admin1 or (f"{country}:unplaced" if country else "outside")


def coverage(sites: pa.Table, features: pa.Table | None, silver: dict[tuple[str, str], pa.Table]) -> dict:
    """`coverage.json`: per attribute, for all of gold, per region, and per source's silver. `silver` maps
    (entity, source_id) to that source's silver table."""

    def by_region(t: pa.Table, entity: str) -> dict:
        keys = [region_key(c, a) for c, a in zip(t["country"].to_pylist(), t["admin1"].to_pylist())]
        out = {}
        for k in sorted(set(keys)):
            idx = pa.array([j for j, x in enumerate(keys) if x == k], pa.int64())
            out[k] = table_coverage(t.take(idx), entity, "gold")
        return out

    doc: dict = {
        "version": 1,
        "grade_of": "values with provenance source, derived or inferred",
        "gold": {},
        "silver": {},
    }
    for entity, t in (("site", sites), ("feature", features)):
        if t is not None:
            doc["gold"][entity] = {"all": table_coverage(t, entity, "gold"), "region": by_region(t, entity)}
    for (entity, sid), t in sorted(silver.items()):
        doc["silver"].setdefault(entity, {})[sid] = table_coverage(t, entity, "silver")
    return doc


# --------------------------------------------------------------------------- migration of committed silver


def records_from_bronze(t: pa.Table) -> list[dict]:
    """A bronze bucket as the fetcher's records (what `transform.silver_table` reads): id, geometry, properties."""
    props = [c for c in t.column_names if not c.startswith("_")]
    return [
        {"id": r["_native_id"], "geometry": [r["_lon"], r["_lat"]], "properties": {c: r[c] for c in props}}
        for r in t.to_pylist()
    ]


def main(argv: list[str] | None = None) -> int:
    """Bring every committed silver file to the current schema and mapping, as a rebuild from raw would write it.

    A column the schema gained is null unless the source's mapping states it, in which case the source's silver is rebuilt
    from its committed bronze bucket and the new columns are taken from that, after checking that every column the file
    already had (row_hash apart) is identical in the rebuild. Companions are then added from the mapping."""
    import pyarrow.parquet as pq

    from . import schema, transform

    changed = total = rebuilt = 0
    for sid, src in sorted(config.all_sources().items()):
        entity = config.entity(src)
        mapping = config.mapping(sid)
        target = schema.SILVER if entity == "site" else schema.SILVER_FEATURES
        base = schema.SILVER_BASE if entity == "site" else schema.SILVER_FEATURES_BASE
        for f in sorted(config.silver_dir(sid).glob("*.parquet")):
            t = pq.read_table(f)
            t = t.select([c for c in t.column_names if "__" not in c or c.endswith(NOTE)])
            missing = [c for c in base.names if c not in t.column_names]
            if missing:
                built = None
                if any(c in mapping["fields"] for c in missing):
                    bronze = config.DATA / "bronze" / sid / f.name
                    fn = transform.silver_table if entity == "site" else transform.silver_features_table
                    built = fn(sid, records_from_bronze(pq.read_table(bronze)), mapping, src)
                    old = [
                        c for c in t.column_names if "__" not in c and c != "row_hash"
                    ]  # row_hash hashes the raw records, which bronze does not keep
                    assert built.select(old).equals(t.select(old)), (
                        f"{f}: a rebuild from bronze differs in the columns the file has"
                    )
                    rebuilt += 1
                for c in missing:
                    t = t.append_column(
                        base.field(c),
                        built[c]
                        if built is not None and c in built.column_names
                        else pa.nulls(t.num_rows, base.field(c).type),
                    )
                    if built is not None and c + NOTE in built.column_names:
                        t = t.append_column(c + NOTE, built[c + NOTE])
                t = t.select([c for c in base.names] + [c for c in t.column_names if c.endswith(NOTE)])
            t = add_companions(t, entity, sid, mapping)
            assert t.schema.equals(target), f
            data = transform.to_parquet(t)
            total += 1
            if not f.exists() or f.read_bytes() != data:
                f.write_bytes(data)
                changed += 1
    print(f"attributes: silver files={total} rebuilt from bronze={rebuilt} rewritten={changed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
