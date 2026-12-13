"""The mapping engine (SPEC-MODEL 6, 7): one staged table in, statements, entities, relations and records out.

    map_table(product, table_id, staged, mapping, registry) -> MappedTable

Pure and deterministic: the same staged table, mapping and registry give the same bytes. Output goes to the store
layer `canonical` (SPEC-MODEL 2.3), never to git. Row kinds built: site, working, statements, activity, measure,
link and place; see `ROW_KINDS`. A line that no handler reads is an error, never silently skipped.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import re

import pyarrow as pa
import shapely

from .. import ids, measure, values
from . import MODEL_VERSION, crosswalk, statements as S
from .mapping2 import ADDED_COLUMNS, GEOMETRY_COLUMN, Mapping, line_disposition, table_key
from .registry import Registry, load as load_registry
from .rules import documents as r_doc, names as r_names, production as r_prod, resources as r_res, text as r_text, workings as r_work

ROW_KINDS = ("site", "working", "statements", "activity", "measure", "link", "place")
STAGES = ("staged", "mapped", "resolved")
REASONS = ("excluded_table", "duplicate_row", "no_key", "failed_check", "no_subject", "no_rule_yet")


@dataclasses.dataclass
class MappedTable:
    product: str
    table: str
    statements: pa.Table
    entities: dict[str, pa.Table]
    relations: pa.Table
    records: pa.Table
    unhandled: dict[str, int]  # rule name -> values a rule could not read (counted, never dropped)
    drift: dict[str, dict[str, int]]  # crosswalk stem -> values with no row


# ---------------------------------------------------------------------------------------------------------------

def _clean(v, nulls=()):
    if isinstance(v, str):
        v = v.strip()
        if v == "" or v in nulls:
            return None
    return v


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f or f in (float("inf"), float("-inf")) else f


def _epoch_date(v) -> dt.date | None:
    if v is None:
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    n = _num(v)
    return None if n is None else (dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(milliseconds=n)).date()


def row_hash(record: dict) -> str:
    """The format-1 row hash: sha256 of the canonical JSON of the record as bronze keeps it (`transform.silver_table`)."""
    return hashlib.sha256(json.dumps([record], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


class Run:
    """State of mapping one staged table."""

    def __init__(self, product: str, table_id: str, mapping: Mapping, reg: Registry, context: dict | None):
        self.product, self.table_id, self.mapping, self.reg = product, table_id, mapping, reg
        self.key, self.spec = mapping.spec_for(table_id)
        self.context = context or {}
        self.row_spec = self.spec.get("row") or {}
        self.kind = self.row_spec.get("kind")
        self.cols = self.spec.get("columns") or {}
        self.nulls = tuple(mapping.defaults.get("null_values") or ())
        self.zero_null = set(mapping.defaults.get("zero_is_null") or ())
        self.stm: list[dict] = []
        self.rel: list[dict] = []
        self.rec: list[dict] = []
        self.ent: dict[str, dict[str, dict]] = {}
        self.unhandled: dict[str, int] = {}
        self.drift: dict[str, dict[str, int]] = {}
        self.tseg = ids.table_segment(self.key)
        self.ns_default = self.row_spec.get("namespace") or self.spec.get("namespace")

    # ---- identity
    def ns_source_id(self, ns: str) -> str:
        n = self.mapping.namespaces.get(ns)
        if n is None:
            return ns  # a namespace of another product's mapping (e.g. au_qld_minocc from the abandoned-mines mapping): its source id
        return n.get("legacy_source_id") or n["new_source_id"]

    def record_id(self, row) -> str:
        return f"ama://record/{self.mapping.jurisdiction}/{self.product}/{self.tseg}/{ids.row_segment(str(row['_row']))}"

    def site_ns(self, native: str) -> str:
        """The namespace of a site number seen in a table of this product (SPEC-MODEL 7.2 subject rule)."""
        ns = (self.row_spec.get("subject") or {}).get("namespace") or self.ns_default
        live = self.context.get("live_sites")
        if ns == "au_qld_minocc" and live is not None and native not in live:
            own = self.context.get("own_sites")
            if own is not None and native in own:
                return "au_qld_minocc_db"
            return ns  # an unresolved subject keeps the live namespace: its relations are kept, ledger reason no_subject
        return ns

    def subject(self, row) -> tuple[str | None, str | None, str | None]:
        """(subject_id, subject_kind, namespace) of a row."""
        rs = self.row_spec
        if self.kind in ("site", "working"):
            ns = self.ns_default if self.kind == "working" else self.site_ns(self._native(row, rs["key"][0]))
            return f"{self.ns_source_id(ns)}:{self._native(row, rs['key'][0])}", self.kind, ns
        sub = rs.get("subject") or {}
        if sub.get("kind") == "site":
            col = sub.get("key")
            native = self._native(row, col)
            if native is None:
                return None, "site", None
            ns = self.site_ns(native)
            return f"{self.ns_source_id(ns)}:{native}", "site", ns
        if sub.get("join"):
            return None, sub.get("kind"), None  # resolved by the caller's join (layers 44, 60)
        return None, None, None

    def _native(self, row, col) -> str | None:
        v = _clean(row.get(col), self.nulls)
        if v is None:
            return None
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        s = str(v)
        return str(int(s)) if re.fullmatch(r"0*\d+", s) else s

    # ---- cell access
    def cell(self, row, col):
        v = _clean(row.get(col), self.nulls)
        if col in self.zero_null and v in (0, 0.0, "0"):
            return None
        return v

    def evidence(self, row, *cols) -> str:
        return f"{self.product}/{self.key}/{row['_row']}/" + "+".join(cols)

    def basis(self, col: str, rule: str | None = None) -> int:
        if rule:
            return values.basis_key({"kind": "rule", "rule_id": rule, "version": self.reg.rule(rule)["version"], "product": self.product, "table": self.key, "column": col, "mapping_version": self.mapping.version})
        return values.basis_key({"kind": "source", "product": self.product, "table": self.key, "column": col, "mapping_version": self.mapping.version})

    def conf(self, line: dict) -> float:
        return float(line.get("confidence", self.mapping.defaults.get("confidence", 1.0)))

    def emit(self, row, subj, kind, attribute, value, col, line=None, *, of_term=None, emit_key=None, original=None, note=None,
             provenance="source", rule=None, confidence=None, rank="normal", reason=None, cols=None, checks=None):
        line = line or {}
        self.stm.append(S.make(
            record_id=self.record_id(row), subject_id=subj, subject_kind=kind, attribute=attribute, value=value, of_term=of_term, emit_key=emit_key,
            rank=rank, reason=reason, original=original, note=note, provenance=provenance, basis=self.basis(col, rule),
            confidence=self.conf(line) if confidence is None else confidence, evidence=self.evidence(row, *(cols or [col])), checks_failed=checks))

    def count_unhandled(self, rule: str):
        self.unhandled[rule] = self.unhandled.get(rule, 0) + 1

    def note_drift(self, stem: str, value):
        d = self.drift.setdefault(stem, {})
        d[str(value).strip()] = d.get(str(value).strip(), 0) + 1


# ---------------------------------------------------------------------------------------------------------------
# value builders for a `map` line

def _term_from_crosswalk(run: Run, line: dict, v, attr_vocab: str | None):
    stem = run.mapping.crosswalk_stem(line["crosswalk"])
    m = crosswalk.lookup(stem, v, run.reg)
    src = str(v).strip()
    if m is crosswalk.UNMAPPED:
        run.note_drift(stem, v)
        return S.term(attr_vocab or "", None, src, "unmapped"), 0.0
    if m.code is None:
        return S.term(attr_vocab or "", None, src, "none"), m.confidence
    return S.term(m.vocabulary, m.code, src, m.predicate), m.confidence


def _commodity_term_by_name(run: Run, v) -> tuple[str | None, str | None]:
    vocab = run.reg.vocabulary("commodity")
    key = str(v).strip().upper()
    for code, t in (vocab.get("terms") or {}).items():
        names_ = [t.get("label", "")] + list(t.get("aliases") or [])
        if key == str(code).upper() or any(key == str(n).upper() for n in names_):
            return "commodity", str(code)
    return None, None


def _attr_info(run: Run, attr: str) -> dict | None:
    ent = {"site": "site", "working": "working", "activity": "activity", "measure": "measure", "place": "place"}.get(run.kind)
    for e in (ent, "site", "working", "activity", "measure"):
        if e and run.reg.has_attribute(e, attr):
            return run.reg.attribute(e, attr)
    return None


def _statement_value(run: Run, attr: str, v, line: dict, row, col):
    """The (value, confidence factor) a plain `map` line builds, by the attribute's registry value type."""
    info = _attr_info(run, attr) or {}
    vt = info.get("value_type", "text")
    if "crosswalk" in line and line.get("op") in (None, "upper"):
        # `op: upper` is applied first, then the crosswalk matches the transformed value (the coal rank codes are upper case in the file)
        return _term_from_crosswalk(run, line, str(v).upper() if line.get("op") == "upper" else v, info.get("vocabulary"))
    if "term" in line:
        t = line["term"]
        if t.get("by_name"):
            vocab, code = _commodity_term_by_name(run, v)
            return S.term(vocab or t["by_name"], code, str(v).strip(), "exact" if code else "unmapped"), 1.0
        up = str(v).strip().upper() if not t.get("fold_case") else str(v).strip().upper()
        return S.term(f"{run.product}.{attr}", up, str(v).strip(), "source"), 1.0
    if line.get("name"):
        n = line["name"]
        return S.name(str(v).strip(), n.get("kind", "preferred"), n.get("lang", "en"), n.get("script", "Latn")), 1.0
    op = line.get("op")
    if op == "float":
        f = _num(v)
        return (None, 1.0) if f is None else (S.quantity(f, info.get("unit") or line.get("unit"), unit_si=info.get("unit")), 1.0)
    if op == "epoch_ms_date":
        d = _epoch_date(v)
        return (None, 1.0) if d is None else (S.time(d, None, "day"), 1.0)
    if op == "upper":
        return S.term(f"{run.product}.{attr}", str(v).strip().upper(), str(v).strip(), "source"), 1.0
    if op == "yn":
        b = {"Y": True, "N": False}.get(str(v).strip().upper())
        return (None, 1.0) if b is None else (S.flag(b), 1.0)
    if line.get("period"):
        p = line["period"]
        d = _epoch_date(v) if p.get("precision", "day") == "day" else None
        if d is None and p.get("precision") == "year":
            n = _num(v)
            d = dt.date(int(n), 1, 1) if n is not None and 1 <= n <= 9999 else None
        return (None, 1.0) if d is None else (S.time(d, None, p.get("precision", "day")), 1.0)
    if vt in ("quantity", "count"):
        f = _num(v)
        return (None, 1.0) if f is None else (S.quantity(f, line.get("unit") or info.get("unit"), unit_si=info.get("unit"), count=vt == "count"), 1.0)
    if vt == "term":
        return S.term(info.get("vocabulary") or f"{run.product}.{attr}", str(v).strip().upper(), str(v).strip(), "source"), 1.0
    if vt == "flag":
        return S.flag(str(v).strip().upper() in ("Y", "TRUE", "1")), 1.0
    return S.text(str(v).strip(), None, run.mapping.defaults.get("lang", "en")), 1.0


def _map_line(run: Run, row, subj, kind, col, line):
    attrs = line["map"]
    if isinstance(attrs, dict):  # a route
        v = run.cell(row, col)
        if v is None:
            run.count_unhandled(f"route_null:{col}")
            return
        route = str(row.get(attrs["route_by"]) or "").strip().upper()
        attr = attrs.get("routes", {}).get(route, attrs.get("default"))
        t = line.get("term") or {}
        of = None
        if t.get("of_term_from"):
            of = (str(row.get(t["of_term_from"]) or "").strip().upper() or None)
        ctx = [c for c in run.cols if (run.cols[c].get("part_of") == col and run.cols[c].get("as") == "note")]
        note = "; ".join(str(row[c]).strip() for c in ctx if _clean(row.get(c)) is not None) or None
        ctxc = [c for c in run.cols if (run.cols[c].get("part_of") == col and run.cols[c].get("as") == "context")]
        if ctxc and _clean(row.get(ctxc[0])) is not None and note is None:
            note = None
        run.emit(row, subj, kind, attr, S.term(f"{run.product}.{attr}", str(v).strip().upper(), str(v).strip(), "source"), col, line, of_term=of, original=str(v).strip(), note=note)
        return
    attr_list = [attrs] if isinstance(attrs, str) else list(attrs)
    rule = line.get("rule")
    if rule:
        handler = RULE_HANDLERS.get(rule)
        if handler is None:
            raise NotImplementedError(f"{run.product} {run.key}.{col}: rule {rule} has no handler")
        handler(run, row, subj, kind, col, line, attr_list)
        return
    if line.get("geometry") or attr_list == ["position"]:
        _position(run, row, subj, kind, col, line)
        return
    if "period" in line and "from" in line["period"]:
        _period_line(run, row, subj, kind, col, line, attr_list[0])
        return
    if line.get("unit_from") or (line.get("unit") and attr_list[0] in ("commodity_amount", "ore_amount")):
        _amount_line(run, row, subj, kind, col, line, attr_list[0])
        return
    v = run.cell(row, col)
    if v is None:
        return
    attr = attr_list[0]
    value, factor = _statement_value(run, attr, v, line, row, col)
    if value is None:
        run.count_unhandled(f"value:{attr}")
        return
    of = None
    of_spec = line.get("of_term")
    if isinstance(of_spec, dict) and of_spec.get("from"):
        src = run.cell(row, of_spec["from"])
        if src is not None:
            if of_spec.get("crosswalk"):
                m = crosswalk.lookup(run.mapping.crosswalk_stem(of_spec["crosswalk"]), src, run.reg)
                of = f"{m.vocabulary}:{m.code}" if m is not crosswalk.UNMAPPED and m.code else None
            else:
                of = str(src).strip().upper()
    note = None
    extra = [c for c in run.cols if run.cols[c].get("part_of") == col and run.cols[c].get("as") == "note"]
    if extra:
        note = "; ".join(str(row[c]).strip() for c in extra if _clean(row.get(c)) is not None) or None
    run.emit(row, subj, kind, attr, value, col, line, original=str(v).strip(), note=note, of_term=of, confidence=run.conf(line) * (factor if line.get("overlap_as") is None and "crosswalk" in line and factor else 1.0) if "crosswalk" in line else None)


def _position(run: Run, row, subj, kind, col, line):
    wkb = row.get("_geometry")
    crs = line.get("crs") or run.mapping.defaults.get("crs") or "EPSG:4283"
    acc = None
    for c, ln in run.cols.items():
        if ln.get("part_of") == (col if col != "shape" else "shape") and ln.get("as") == "accuracy_m":
            acc = _num(run.cell(row, c))
    if line.get("accuracy_m") and isinstance(line["accuracy_m"], str) and line["accuracy_m"] in row:
        acc = _num(run.cell(row, line["accuracy_m"]))
    if wkb is None and line.get("lon"):  # a point from two columns (the 2017 Location LAT94, long94)
        lat, lon = _num(run.cell(row, col)), _num(run.cell(row, line["lon"]))
        if lat is None or lon is None:
            return
        wkb = shapely.to_wkb(shapely.Point(lon, lat))
    if wkb is None:
        return
    run.emit(row, subj, kind, "position", S.geometry(wkb, crs, acc, line.get("represents")), col, line, original=None)


def _period_line(run: Run, row, subj, kind, col, line, attr):
    p = line["period"]
    a, b = run.cell(row, p["from"]), run.cell(row, p["to"]) if p.get("to") else None
    toy = lambda v: (dt.date(int(_num(v)), 1, 1), "year") if _num(v) is not None and 1 <= _num(v) <= 9999 else (None, "unknown")  # noqa: E731
    fa = toy(a)[0] if a is not None else None
    fb = toy(b)[0] if b is not None else None
    if hasattr(a, "date"):
        fa = a.date()
    if hasattr(b, "date"):
        fb = b.date()
    if fa is None and fb is None and not p.get("from_label"):
        return
    label = None
    if p.get("from_label"):  # a named geological period: label and Ma bounds
        fl, tl = run.cell(row, p["from_label"]), run.cell(row, p["to_label"]) if p.get("to_label") else None
        label = fl if tl in (None, fl) else f"{fl} to {tl}"
        if fl is None:
            return
        run.emit(row, subj, kind, attr, S.time(None, None, "geological", label), col, line, original=str(label), cols=[col])
        return
    run.emit(row, subj, kind, attr, S.time(fa, fb, p.get("precision", "year")), col, line, original=f"{a}|{b}")


def _amount_line(run: Run, row, subj, kind, col, line, attr):
    v = _num(run.cell(row, col))
    if v is None:
        return
    unit = line.get("unit")
    if line.get("unit_from"):
        w = run.cell(row, line["unit_from"])
        unit = run.mapping.units.get(str(w).strip()) if w is not None else None
    of = None
    if isinstance(line.get("of_term"), dict) and line["of_term"].get("commodity"):
        of = f"commodity:{line['of_term']['commodity']}"
    info = _attr_info(run, attr) or {}
    run.emit(row, subj, kind, attr, S.quantity(v, unit, unit_si=info.get("unit")), col, line, of_term=of, emit_key=line.get("emit_key"), original=str(row.get(col)).strip(), cols=[col] + ([line["unit_from"]] if line.get("unit_from") else []))


# ---------------------------------------------------------------------------------------------------------------
# rules as `map` lines

def _rule_commodity_list(run, row, subj, kind, col, line, attrs):
    v = run.cell(row, col)
    if v is None:
        return
    sep = None if line.get("sep") == "whitespace" else line.get("sep", ";")
    parts = r_work.commodity_list(str(v), sep)
    seen = set()
    for p in parts:
        stem = run.mapping.crosswalk_stem(line["crosswalk"])
        m = crosswalk.lookup(stem, p["code"], run.reg) if p["code"] else crosswalk.UNMAPPED
        if "commodity_codes" in attrs and p["code"] not in seen:
            run.emit(row, subj, kind, "commodity_codes", S.term(f"{run.product}.commodity_code", p["code"], p["code"], "source"), col, line, original=str(v).strip(), emit_key=p["code"], rule="commodity_list_v1")
        if "commodity" in attrs and p["code"] not in seen:
            if m is crosswalk.UNMAPPED:
                run.note_drift(stem, p["code"])
                value = S.term("commodity", None, p["code"], "unmapped")
            elif m.code is None:
                value = S.term("commodity", None, p["code"], "none")
            else:
                value = S.term(m.vocabulary, m.code, p["code"], m.predicate)
            run.emit(row, subj, kind, "commodity", value, col, line, original=str(v).strip(), emit_key=p["code"], rule="commodity_list_v1")
        if "commodity_size_class" in attrs and p["size"] and p["code"] not in seen:
            sm = crosswalk.lookup(run.mapping.crosswalk_stem(line["size_crosswalk"]), p["size"], run.reg)
            of = f"commodity:{m.code}" if m is not crosswalk.UNMAPPED and m.code else f"commodity:{p['code']}"
            if sm is not crosswalk.UNMAPPED and sm.code is not None:
                run.emit(row, subj, kind, "commodity_size_class", S.term(sm.vocabulary, sm.code, p["size"], sm.predicate), col, line, original=p["token"], of_term=of, emit_key=p["code"], rule="commodity_list_v1")
        seen.add(p["code"])


def _rule_size_band(run, row, subj, kind, col, line, attrs):
    v = run.cell(row, col)
    if v is None:
        return
    b = r_work.size_band(str(v), tuple(line.get("strip_prefix") or ()))
    if b is None:
        run.count_unhandled("size_band_v1")
        return
    if b["qualifier"] == "eq":
        val = S.quantity(b["value"], b["unit"], "eq", "t")
    else:
        val = S.quantity(None, b["unit"], b["qualifier"], "t", vmin=b["vmin"], vmax=b["vmax"])
    run.emit(row, subj, kind, "main_commodity_size", val, col, line, original=str(v).strip(), provenance="derived", rule="size_band_v1")


def _rule_working_flag(run, row, subj, kind, col, line, attrs):
    v = run.cell(row, col)
    if v is None:
        return
    f = r_work.working_flag(v)
    if f is None:
        run.count_unhandled("working_flag_v1")
        return
    spec = line["of_term"]
    m = crosswalk.lookup(run.mapping.crosswalk_stem(spec["crosswalk"]), spec["value"], run.reg)
    of = f"{m.vocabulary}:{m.code}" if m is not crosswalk.UNMAPPED and m.code else None
    ek = line.get("emit_key")
    run.emit(row, subj, kind, "working_presence", S.term("working_presence", f["presence"], str(v).strip(), "exact"), col, line, of_term=of, emit_key=ek, original=str(v).strip(), rule="working_flag_v1")
    if f["count"] is not None or str(v).strip().upper() != "Y":
        run.emit(row, subj, kind, "working_count", S.quantity(float(f["count"]), "1", count=True), col, line, of_term=of, emit_key=ek, original=str(v).strip(), rule="working_flag_v1")


def _rule_host_rock(run, row, subj, kind, col, line, attrs):
    v = run.cell(row, col)
    if v is None:
        return
    s = r_work.host_rock_split(str(v))
    if s is None:
        run.count_unhandled("host_rock_split_v1")
        return
    for attr, key in (("host_unit", "unit"), ("host_age", "age"), ("host_lithology", "lithology")):
        if s[key]:
            run.emit(row, subj, kind, attr, S.term(f"{run.product}.{attr}", s[key].upper(), s[key], "source"), col, line, original=str(v).strip(), emit_key=line.get("emit_key"), rule="host_rock_split_v1")


RULE_HANDLERS = {
    "commodity_list_v1": _rule_commodity_list,
    "size_band_v1": _rule_size_band,
    "working_flag_v1": _rule_working_flag,
    "host_rock_split_v1": _rule_host_rock,
}


# ---------------------------------------------------------------------------------------------------------------
# text lines

def _template(run: Run, row, tpl: str) -> str | None:
    """`sheet100k-{sheet_100_no}`: column values into a key; None when any is empty."""
    out = tpl
    for name in re.findall(r"\{([^}]+)\}", tpl):
        v = run.cell(row, name)
        if v is None:
            return None
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        out = out.replace("{" + name + "}", str(v))
    return out


def _relate_line(run: Run, row, subj, kind, col, line):
    r = line["relate"]
    rk = r.get("kind")
    if subj is None:
        return
    rel_kind = r["relation"]
    link_rule = r.get("link_rule")
    rid = run.record_id(row)
    if rk == "site":
        native = run._native({col: row.get(col)}, col) if run.cell(row, col) is not None else None
        if native is None or native in (r.get("null_values") or []) or str(row.get(col)).strip() in {str(x) for x in (r.get("null_values") or [])}:
            return
        to_id = f"{run.ns_source_id(r['namespace'])}:{native}"
    elif rk == "place":
        key = _template(run, row, r["key"])
        if key is None:
            return
        pk = ids.slug(key) if key else key
        to_id = f"ama://place/{run.mapping.jurisdiction}/{(r.get('place_kind') or 'other').lower()}/{pk}"
        run.ent.setdefault("place", {})[to_id] = {"place_id": to_id, "place_kind": r.get("place_kind"), "name": None, "code": str(run.cell(row, col))}
    elif rk == "document":
        x = r_doc.doc_ref(str(run.cell(row, col))) if r.get("key_rule") == "doc_ref_v1" and run.cell(row, col) is not None else None
        if x == "unhandled":
            run.count_unhandled("doc_ref_v1")
            return
        if not x:
            if r.get("key_rule") is None and run.cell(row, col) is not None and r.get("key"):
                key = _template(run, row, r["key"].replace("{REFERENCE lower, no space}", "{REFERENCE}"))
                if key is None:
                    return
                x = {"id": f"ama://doc/{key}", "system": r.get("system"), "native_ref": str(run.cell(row, col))}
            else:
                return
        to_id = x["id"]
        run.ent.setdefault("document", {})[to_id] = {"document_id": to_id, "system": x["system"], "native_ref": x["native_ref"], "document_type": r.get("document_type")}
    elif rk == "tenure":
        v = run.cell(row, col)
        x = r_doc.tenure_ref(str(v)) if v is not None else None
        if x == "unhandled":
            run.count_unhandled("tenure_ref_v1")
            return
        if not x:
            return
        to_id = x["id"]
        run.ent.setdefault("tenure", {})[to_id] = {"tenure_id": to_id, "tenure_type": x["tenure_type"], "type_code": x["prefix"], "number": x["number"], "historic": False, "jurisdiction": run.mapping.jurisdiction}
    elif rk == "party":
        v = run.cell(row, col)
        if v is None:
            return
        key = r_names.name_key(str(v))
        if not key:
            return
        to_id = f"ama://party/{run.mapping.jurisdiction}/{key}"
        run.ent.setdefault("party", {})[to_id] = {"party_id": to_id, "name": str(v).strip(), "party_kind": r_names.party_kind(str(v)), "jurisdiction": run.mapping.jurisdiction}
    else:
        raise NotImplementedError(f"{run.product} {run.key}.{col}: relate kind {rk!r}")
    run.rel.append({"relation_id": S.relation_id(rel_kind, subj, to_id, r.get("role"), rid), "relation": rel_kind, "from_id": subj, "to_id": to_id, "role": r.get("role"),
                    "valid_from": None, "valid_to": None, "t_precision": None, "link_rule": link_rule or "key", "link_distance_m": None, "provenance": "source",
                    "confidence": run.conf(line), "basis": run.basis(col), "evidence": run.evidence(row, col), "record_id": rid, "rank": "normal"})


def _text_line(run: Run, row, subj, kind, col, line):
    t = line["text"]
    v = run.cell(row, col)
    if v is None:
        return
    attr = t.get("attribute", "narrative")
    tkind = t.get("kind")
    if t.get("kind_from"):
        tkind = None
    facets = t.get("facets") or []
    text_value = str(v).strip()
    publish = all(f.get("publish", True) for f in facets if f.get("mode") == "display")
    note = None if publish else "publish:false"
    # rule facets first: dimensions_v1 reads the text exactly as the format-1 mapping does
    for f in facets:
        if f.get("mode") != "rule":
            continue
        if f["rule"] == "dimensions_v1":
            for a in f.get("attributes", []):
                axis = a[:-2]
                got = measure.dimension(text_value, axis, (f.get("max_valid") or {}).get(a))
                if got:
                    value, qual = got
                    run.emit(row, subj, kind, a, S.quantity(value, "m", qual, "m"), col, line, original=text_value, note=qual, provenance="derived",
                             rule="dimensions_v1", confidence=run.conf(line) * (f.get("qualifiers") or {}).get(qual, 1.0) * 1.0)
        elif f["rule"] == "depth_phrase_v1":
            got = r_text.depth_phrase(text_value)
            if got:
                run.emit(row, subj, kind, "depth_m", S.quantity(got["depth_m"], "m", None, "m"), col, line, original=got["original"], provenance="derived", rule="depth_phrase_v1",
                         confidence=0.6 * run.conf(line))
    if any(f.get("mode") == "display" for f in facets) or not facets:
        run.emit(row, subj, kind, attr, S.text(text_value, tkind, run.mapping.defaults.get("lang", "en")), col, line, original=text_value, note=note)


# ---------------------------------------------------------------------------------------------------------------

def map_table(product: str, table_id: str, staged: pa.Table, mapping: Mapping, reg: Registry | None = None, context: dict | None = None) -> MappedTable:
    """Map one staged table. `context`: {"live_sites": set of site numbers of the live layer, "own_sites": the 2017-only ones}."""
    reg = reg or load_registry()
    run = Run(product, table_id, mapping, reg, context)
    if run.spec.get("disposition") != "map":
        return _result(run, staged, [])
    if run.kind not in ROW_KINDS:
        raise NotImplementedError(f"{product} {run.key}: row kind {run.kind!r}")
    rows = staged.to_pylist()
    for row in rows:
        subj, skind, ns = run.subject(row)
        status = "mapped"
        n0 = len(run.stm)
        if run.kind in ("site", "working"):
            _core(run, row, subj, run.kind, ns)
        for col, line in run.cols.items():
            d = line_disposition(line)[0]
            if d == "map":
                if subj is None:
                    continue
                _map_line(run, row, subj, skind or run.kind, col, line)
            elif d == "text":
                if subj is None:
                    continue
                _text_line(run, row, subj, skind or run.kind, col, line)
            elif d == "relate":
                _relate_line(run, row, subj, skind or run.kind, col, line)
        if subj is None:
            status = "no_subject"
        run.rec.append({"record_id": run.record_id(row), "_row": str(row["_row"]), "subject_id": subj, "kind": run.kind, "stage": "mapped" if status == "mapped" else "staged",
                        "reason": None if status == "mapped" else status, "row_hash": row_hash_for(run, row)})
    return _result(run, staged, rows)


def row_hash_for(run: Run, row) -> str:
    return row_hash(staged_record(row, run.row_spec.get("key", ["objectid"])[0] if run.kind in ("site", "working") else "_row"))


def staged_record(row: dict, native_col: str) -> dict:
    """A staged row in the shape bronze keeps (`{id, geometry, properties}`), the input format-1 mappings read."""
    props = {k: (int(v.timestamp() * 1000) if isinstance(v, dt.datetime) else v)  # bronze keeps dates as epoch milliseconds
             for k, v in row.items() if k not in ADDED_COLUMNS and not k.endswith("__raw")}
    lon, lat = row.get("_lon"), row.get("_lat")
    return {"id": str(row.get(native_col)), "geometry": [lon, lat] if lon is not None else None, "properties": props}


def _core(run: Run, row, subj, kind, ns):
    """The core row of a site or working (kinds.yaml): preferred name, status, position, plus bookkeeping."""
    key = run.row_spec["key"][0]
    core = {"namespace": run.ns_source_id(ns), "native_id": run._native(row, key), "product": run.product, "record_id": run.record_id(row)}
    if kind == "site":
        core["site_uid"] = subj
        compat = {}
        for col, line in run.cols.items():
            if line.get("part_of") == "shape" or line.get("as") in ("compat_lat", "compat_lon"):
                if line.get("as") == "compat_lat":
                    compat["lat"] = _num(run.cell(row, col))
                elif line.get("as") == "compat_lon":
                    compat["lon"] = _num(run.cell(row, col))
                elif line.get("as") == "accuracy_m":
                    compat["accuracy_m"] = _num(run.cell(row, col))
        core.update(compat)
        run.ent.setdefault("site", {})[subj] = core
    else:
        core["feature_uid"] = subj
        core["lon"], core["lat"] = row.get("_lon"), row.get("_lat")
        core["crs"] = row.get("_crs")
        core["geom_wkb"] = row.get("_geometry")
        core["geometry_type"] = shapely.from_wkb(row["_geometry"]).geom_type if row.get("_geometry") else None
        run.ent.setdefault("working", {})[subj] = core


def _result(run: Run, staged: pa.Table, rows) -> MappedTable:
    ents = {}
    for k, d in run.ent.items():
        schema = S.entity_schema(k, run.reg)
        key = schema.names[0]
        ents[k] = S.table([{n: r.get(n) for n in schema.names} for r in d.values()], schema, [key])
    if False:
        pass
    rec_schema = S.RECORD.append(pa.field("row_hash", pa.string()))
    return MappedTable(
        run.product, run.key, S.table(run.stm, S.STATEMENT, S.STATEMENT_KEY), ents, S.table(run.rel, S.RELATION, S.RELATION_KEY),
        S.table(run.rec, rec_schema, ["record_id"]), run.unhandled, run.drift)
