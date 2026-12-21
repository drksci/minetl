"""The model's gold columns per site record (SPEC-MODEL 9.2), compiled from the canonical layer into the full
compatibility silver: one value and its companions (provenance, confidence, basis, note) for every attribute that
catalog/model/attributes.yaml declares with `gold:` (and is not omitted). Which statement a value comes from follows
compat's competition order (rank, provenance, product precedence, confidence, record). Derived columns name their
rule (catalog/ontology/derivations.yaml) as basis."""

from __future__ import annotations

import collections
import functools

import pyarrow as pa

from .. import attributes as A
from .. import config, values
from . import compat

BOUNDS = ("at_least", "at_most", "approx", "range")
QUALIFIER = {"lt": "at_most", "le": "at_most", "gt": "at_least", "ge": "at_least"}
DERIVED_WITHOUT_RULE = {
    "in_current_release": "in_current_release_v1"
}  # the engine derives it from the release sets, not a mapping rule
ACTIVITY_WORKED = ("PRODUCTION", "MINING_PERIOD")


def gold_columns() -> list[dict]:
    """Registry entries (attributes.registry) of the model's gold columns that silver carries (not derived at gold)."""
    return [
        a for a in A.attributes("site", "gold") if a.get("model_attribute") and a["survivorship"] != "derived_at_gold"
    ]


@functools.cache
def _vocab(name: str) -> dict:
    return config.ontology(name)["terms"]


def _bare(of_term: str | None) -> str | None:
    """`working_type:SHAFT` -> `SHAFT` (an of_term names its vocabulary)."""
    return of_term.split(":", 1)[-1] if of_term else of_term


def _term(s: dict) -> str | None:
    if s["term_match"] != "none" and s["term_code"]:
        return str(s["term_code"])
    return s["term_source_code"] or None


def _value(attr: str, typ: str, s: dict):
    """A statement's value as the gold column holds it."""
    if attr == "commodity_size_class":
        t = _term(s)
        return f"{_bare(s['of_term'])}={t}" if t and s["of_term"] else None
    if attr == "mineralisation_age":
        return s["t_label"] or (str(s["t_from"].year) if s["t_from"] else None)
    if typ in ("term", "terms"):
        return _term(s)
    if typ == "number":  # a band keeps its bound in the note (_src): <x at most x, >x at least x, a..b up to b
        return s["q_si"] if s["q_si"] is not None else s["q_si_max"] if s["q_si_max"] is not None else s["q_si_min"]
    if typ == "year":
        return s["t_from"].year if s["t_from"] else None
    if typ in ("text", "texts"):
        return s["x_text"] or s["n_text"]
    if typ == "flag":
        return s["b_value"]
    raise ValueError(f"{attr}: no value for gold type {typ}")


USED: dict[
    int, dict
] = {}  # gold basis key -> entry, for the entries gold values rest on (written to data/silver_full/bases.json)


@functools.cache
def _engine_entries(product: str, table: str, cols: str) -> dict[int, dict]:
    """engine.Run.basis entries a statement with this evidence can carry: key -> entry."""
    from . import mapping2, registry

    mv = mapping2.load(product).version if product in mapping2.format2_products() else None
    out = {}
    for col in [c for c in dict.fromkeys(cols.split("+") + [cols]) if c] or [""]:
        e = {"kind": "source", "product": product, "table": table, "column": col, "mapping_version": mv}
        out[values.basis_key(e)] = e
        for rid, r in registry.load().rules.items():
            e = {
                "kind": "rule",
                "rule_id": rid,
                "version": r["version"],
                "product": product,
                "table": table,
                "column": col,
                "mapping_version": mv,
            }
            out[values.basis_key(e)] = e
    return out


def _gold_basis(s: dict, attr: str) -> int:
    """The gold basis of a statement: a source statement rests on its mapping line ({kind: source, source_id: product,
    attribute, mapping_version, fields: [table/column]}, the shape of attributes.resolve); a derived one on its rule
    (attributes.rule_basis, registered in catalog/ontology/derivations.yaml)."""
    product, table, _, cols = ((s["evidence"] or "").split("/", 3) + ["", "", "", ""])[:4]
    e = _engine_entries(product, table, cols).get(int(s["basis"]))
    if e is None:
        raise ValueError(
            f"basis {s['basis']} of a statement with evidence {s['evidence']!r} matches no mapping line or rule"
        )
    if e["kind"] == "source" and s["provenance"] != "source" and attr in DERIVED_WITHOUT_RULE:
        e = {"kind": "rule", "rule_id": DERIVED_WITHOUT_RULE[attr]}
    if (
        e["kind"] == "rule" and s["provenance"] != "source"
    ):  # a rule that only splits stated values (commodity_list_v1) keeps them stated
        g = A.rule_basis(e["rule_id"])
    else:
        g = {
            "kind": "source",
            "source_id": product,
            "attribute": attr,
            "mapping_version": e["mapping_version"],
            "fields": [f"{table}/{e['column']}"],
        }
    k = values.basis_key(g)
    USED[k] = g
    return k


def _src(s: dict) -> tuple[str, float, int, str | None]:
    qual = QUALIFIER.get(s.get("q_qualifier") or "", s.get("q_qualifier"))
    note = qual if qual in BOUNDS else s["note"] if s["note"] in BOUNDS else None
    return (
        s["provenance"],
        values.q(float(s["confidence"] if s["confidence"] is not None else 0.0)),
        _gold_basis(s, s["attribute"]),
        note,
    )


def _rule(rule_id: str, inputs: list[float]) -> tuple[str, float, int, None]:
    r = A.rules()[rule_id]
    return (
        values.DERIVED,
        values.q(values.derived_confidence(r["reliability"], inputs or [1.0])),
        values.basis_key(A.rule_basis(rule_id)),
        None,
    )


def _canonical(subjects: set[str], root) -> dict:
    """Site statements of the model's attributes; ref-linked workings' types; worked years; document counts."""
    import duckdb

    root = root or config.ROOT / "canonical"
    con = duckdb.connect()
    con.register("subj", pa.table({"s": sorted(subjects)}))
    model_attrs = {a["model_attribute"] for a in gold_columns()} | {"commodity", "working_presence"}
    st = compat._canonical_site_statements(subjects, model_attrs, root)
    rel = f"read_parquet('{root}/relations/*.parquet')"
    works = collections.defaultdict(set)
    for sid, wt, conf in con.execute(
        f"""SELECT r.from_id, w.working_type, r.confidence FROM {rel} r JOIN read_parquet('{root}/workings/*.parquet') w ON w.feature_uid = r.to_id
                WHERE r.relation = 'site_working' AND r.link_rule = 'ref' AND w.working_type IS NOT NULL AND r.from_id IN (SELECT s FROM subj)"""
    ).fetchall():
        works[sid].add(wt)
    years = {
        sid: (lo, hi, c)
        for sid, lo, hi, c in con.execute(
            f"""SELECT r.from_id, min(year(a.t_from)), max(year(coalesce(a.t_to, a.t_from))), min(r.confidence) FROM {rel} r
            JOIN read_parquet('{root}/activities/*.parquet') a ON a.activity_id = r.to_id
            WHERE r.relation = 'site_activity' AND a.activity_type IN {ACTIVITY_WORKED} AND a.t_from IS NOT NULL
              AND coalesce(r.rank, 'normal') <> 'deprecated' AND r.from_id IN (SELECT s FROM subj) GROUP BY 1"""
        ).fetchall()
    }
    docs = dict(
        con.execute(
            f"""SELECT from_id, count(DISTINCT to_id) FROM {rel} WHERE relation = 'site_document' AND from_id IN (SELECT s FROM subj) GROUP BY 1"""
        ).fetchall()
    )
    return {"st": st, "works": works, "years": years, "docs": docs}


def compile_rows(rows: list[dict], root=None) -> collections.Counter:
    """Fill the model's gold columns and their companions on each silver row (in place). Returns filled counts."""
    cols = gold_columns()
    data = _canonical({r["site_uid"] for r in rows}, root)
    unknown = (values.UNKNOWN, 0.0, values.basis_key(values.UNKNOWN_BASIS), None)
    comm = _vocab("commodity")
    wtypes = _vocab("working_type")
    n = collections.Counter()
    for r in rows:
        attrs = data["st"].get(r["site_uid"], {})
        got: dict[str, tuple] = {}
        for a in cols:
            attr, typ = a["model_attribute"], a["type"]
            stms = [s for s in attrs.get(attr, []) if _value(attr, typ, s) is not None]
            if attr == "site_kind":
                stms = [s for s in stms if _value(attr, typ, s) != "UNKNOWN"]
            if typ in ("terms", "texts"):
                v = sorted({_value(attr, typ, s) for s in stms}) if stms else []
                comp = _src(min(stms, key=lambda s: compat.PROV_ORDER.get(s["provenance"], 9))) if stms else unknown
            elif stms:
                top = stms[0]
                if a["survivorship"] in ("min", "max") and typ in A.NUMERIC:
                    top = (min if a["survivorship"] == "min" else max)(stms, key=lambda s: _value(attr, typ, s))
                v, comp = _value(attr, typ, top), _src(top)
            else:
                v, comp = (a.get("unknown_value"), unknown)
            got[a["id"]] = (v, comp)
        # derived columns (catalog/ontology/derivations.yaml)
        syms = got.get("commodity_symbols", ([], unknown))
        if syms[0]:
            groups = sorted({comm[c]["group"] for c in syms[0] if c in comm and comm[c].get("group")})
            got["commodity_groups"] = (groups, _rule("commodity_groups_v1", [syms[1][1]]) if groups else unknown)
            code = (r.get("primary_commodity_code") or "").upper()
            term = (
                code
                if code in comm
                else next((k for k, t in comm.items() if str(t.get("label", "")).upper() == code), None)
            )
            pick = term if term in syms[0] else min(syms[0], key=lambda c: (str(comm.get(c, {}).get("label", c)), c))
            got["primary_commodity"] = (pick, _rule("primary_commodity_v1", [syms[1][1]]))
        present = {
            _bare(s["of_term"]) for s in attrs.get("working_presence", []) if _term(s) == "PRESENT" and s["of_term"]
        }
        wt = sorted((present | data["works"].get(r["site_uid"], set())) & set(wtypes))
        if wt:
            got["working_types"] = (wt, _rule("working_types_v1", []))
            realms = sorted({wtypes[t]["realm"] for t in wt if wtypes[t].get("realm")})
            got["working_realms"] = (realms, _rule("working_types_v1", []) if realms else unknown)
        if (y := data["years"].get(r["site_uid"])) is not None:
            got["first_worked_year"] = (y[0], _rule("worked_years_v1", [float(y[2] or 1.0)]))
            got["last_worked_year"] = (y[1], _rule("worked_years_v1", [float(y[2] or 1.0)]))
        if d := data["docs"].get(r["site_uid"]):
            got["document_count"] = (int(d), _rule("document_count_v1", []))
        for a in cols:
            v, (p, c, b, note) = got.get(
                a["id"], (a.get("unknown_value") or ([] if a["type"] in ("terms", "texts") else None), unknown)
            )
            r[a["id"]] = v
            r[a["id"] + A.PROV], r[a["id"] + A.CONF], r[a["id"] + A.BASIS] = p, c, b
            if a.get("note_kinds"):
                r[a["id"] + A.NOTE] = note
            if v not in (None, [], a.get("unknown_value")):
                n[a["id"]] += 1
    return n


def used_bases() -> dict[int, dict]:
    return dict(USED)
