"""The mapping engine (SPEC-MODEL 6, 7): one staged table in, statements, entities, relations and records out.

    map_table(product, table_id, staged, mapping, registry) -> MappedTable

Pure and deterministic: the same staged table, mapping and registry give the same bytes. Output goes to the store
layer `canonical` (SPEC-MODEL 2.3), never to git. Row kinds built: site, working, statements, activity, measure,
link and place; see `ROW_KINDS`. A line that no handler reads is an error, never silently skipped.
"""

from __future__ import annotations

import collections
import dataclasses
import datetime as dt
import hashlib
import json
import re

import pyarrow as pa
import shapely

from .. import config, ids, measure, values
from . import MODEL_VERSION, crosswalk, statements as S
from .mapping2 import ADDED_COLUMNS, GEOMETRY_COLUMN, Mapping, line_disposition, table_key
from .registry import Registry, load as load_registry
from .rules import (
    documents as r_doc,
    names as r_names,
    production as r_prod,
    resources as r_res,
    text as r_text,
    workings as r_work,
)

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
    return (
        None if n is None else (dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(milliseconds=n)).date()
    )


def _release_year(mapping: Mapping) -> int | None:
    """The release year of a product (`release.as_at`), or None when the release is the fetch date (a live service)."""
    a = (mapping.raw.get("release") or {}).get("as_at") if hasattr(mapping, "raw") else None
    if isinstance(a, (dt.date, dt.datetime)):
        return a.year
    m = re.match(r"(\d{4})-", str(a or ""))
    return int(m.group(1)) if m else None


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
        self.dedupe: dict[tuple, int] = {}  # `dedupe: true` lines: statement key -> index in self.stm
        self.relkinds = (
            reg.kinds.get("relation_kinds", {}) if hasattr(reg, "kinds") and isinstance(reg.kinds, dict) else {}
        )
        self.release_year = _release_year(mapping)
        self.no_subject_rows = 0

    # ---- identity
    def ns_source_id(self, ns: str) -> str:
        n = self.mapping.namespaces.get(ns)
        if n is None:
            return ns  # a namespace of another product's mapping (e.g. au_qld_minocc from the abandoned-mines mapping): its source id
        return n.get("former_source_id") or n["new_source_id"]

    def record_id(self, row) -> str:
        return (
            f"ama://record/{self.mapping.jurisdiction}/{self.product}/{self.tseg}/{ids.row_segment(str(row['_row']))}"
        )

    def site_ns(self, native: str) -> str:
        """The namespace of a site number seen in a table of this product (SPEC-MODEL 7.2 subject rule)."""
        ns = (self.row_spec.get("subject") or {}).get("namespace") or self.ns_default
        live = self.context.get("live_sites")
        if ns == "au_qld_minocc" and live is not None and native not in live:
            own = self.context.get("own_sites")
            if own is not None and native in own:
                return "au_qld_minocc_db"
            return (
                ns  # an unresolved subject keeps the live namespace: its relations are kept, ledger reason no_subject
            )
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
        if sub.get("join"):  # statements on another table's entities through a declared join (layers 44, 60)
            jmap = (self.context.get("joins") or {}).get(sub["join"])
            col = next((c for c, ln in self.cols.items() if ln.get("key") == "subject"), None)
            native = self._native(row, col) if col else None
            if jmap is None or native is None:
                return None, sub.get("kind"), None
            return jmap.get(native), sub.get("kind"), None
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

    cur_ev_rows: list[str] | None = None  # a grouped text (text_join_v1): every contributing _row

    def evidence(self, row, *cols) -> str:
        rows = ",".join(self.cur_ev_rows) if self.cur_ev_rows else str(row["_row"])
        return f"{self.product}/{self.key}/{rows}/" + "+".join(c for c in cols if c)

    def basis(self, col: str, rule: str | None = None) -> int:
        if rule:
            return values.basis_key(
                {
                    "kind": "rule",
                    "rule_id": rule,
                    "version": self.reg.rule(rule)["version"],
                    "product": self.product,
                    "table": self.key,
                    "column": col,
                    "mapping_version": self.mapping.version,
                }
            )
        return values.basis_key(
            {
                "kind": "source",
                "product": self.product,
                "table": self.key,
                "column": col,
                "mapping_version": self.mapping.version,
            }
        )

    def conf(self, line: dict) -> float:
        return float(line.get("confidence", self.mapping.defaults.get("confidence", 1.0)))

    def emit(
        self,
        row,
        subj,
        kind,
        attribute,
        value,
        col,
        line=None,
        *,
        of_term=None,
        emit_key=None,
        original=None,
        note=None,
        provenance="source",
        rule=None,
        confidence=None,
        rank="normal",
        reason=None,
        cols=None,
        checks=None,
    ):
        line = line or {}
        if line.get("dedupe"):  # one statement about a keyed entity from many rows; evidence lists every row
            vt, vcols = value
            k = (subj, attribute, emit_key, of_term, S.canonical_value(vt, vcols))
            if k in self.dedupe:
                st = self.stm[self.dedupe[k]]
                st["evidence"] += "," + str(row["_row"])
                return
            self.dedupe[k] = len(self.stm)
        self._core_update(subj, kind, attribute, value)
        self.stm.append(
            S.make(
                record_id=self.record_id(row),
                subject_id=subj,
                subject_kind=kind,
                attribute=attribute,
                value=value,
                of_term=of_term,
                emit_key=emit_key,
                rank=rank,
                reason=reason,
                original=original,
                note=note,
                provenance=provenance,
                basis=self.basis(col, rule),
                confidence=self.conf(line) if confidence is None else confidence,
                evidence=self.evidence(row, *(cols or [col])),
                checks_failed=checks,
            )
        )

    # core columns of non-site kinds filled from their statements (the statement stays: it carries provenance)
    _CORE = {
        ("activity", "period"): "period",
        ("activity", "activity_type"): "activity_type",
        ("activity", "ore_type"): "ore_type",
        ("measure", "category"): "category",
        ("measure", "reporting_code"): "reporting_code",
        ("measure", "as_at_year"): "as_at_year",
        ("measure", "deposit_part"): "deposit_part",
        ("document", "title"): "title",
        ("document", "year"): "year",
        ("document", "document_type"): "document_type",
        ("place", "place_name"): "name",
        ("working", "working_type"): "working_type",
    }

    def _core_update(self, subj, kind, attribute, value):
        f = self._CORE.get((kind, attribute))
        ent = self.ent.get(kind, {}).get(subj) if f else None
        if ent is None:
            return
        vt, c = value
        if f == "period":
            if ent.get("t_from") is None and ent.get("t_to") is None:
                ent.update(t_from=c.get("t_from"), t_to=c.get("t_to"), t_precision=c.get("t_precision"))
        elif vt == "term":
            ent.setdefault(f, None)
            if ent[f] is None and c.get("term_code") is not None:
                ent[f] = c["term_code"]
        elif f in ("year", "as_at_year"):
            if ent.get(f) is None and c.get("t_from") is not None:
                ent[f] = c["t_from"].year
        elif vt == "name":
            ent[f] = ent.get(f) or c.get("n_text")
        elif vt == "text":
            ent[f] = ent.get(f) or c.get("x_text")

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
        names_ = [t.get("name", ""), t.get("label", "")] + list(t.get("aliases") or [])
        if key == str(code).upper() or any(key == str(n).upper() for n in names_):
            return "commodity", str(code)
    return None, None


def _attr_info(run: Run, attr: str, kind: str | None = None) -> dict | None:
    ent = kind or {
        "site": "site",
        "working": "working",
        "activity": "activity",
        "measure": "measure",
        "place": "place",
    }.get(run.kind)
    for e in (ent, "site", "working", "activity", "measure", "document", "place", "tenure", "party"):
        if e and run.reg.has_attribute(e, attr):
            return run.reg.attribute(e, attr)
    return None


def _statement_value(run: Run, attr: str, v, line: dict, row, col, kind: str | None = None):
    """The (value, confidence factor) a plain `map` line builds, by the attribute's registry value type."""
    info = _attr_info(run, attr, kind) or {}
    vt = info.get("value_type", "text")
    if "crosswalk" in line and line.get("op") in (None, "upper"):
        # `op: upper` is applied first, then the crosswalk matches the transformed value (the coal rank codes are upper case in the file)
        return _term_from_crosswalk(
            run, line, str(v).upper() if line.get("op") == "upper" else v, info.get("vocabulary")
        )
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
        return (
            (None, 1.0)
            if f is None
            else (S.quantity(f, info.get("unit") or line.get("unit"), unit_si=info.get("unit")), 1.0)
        )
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
        return (
            (None, 1.0)
            if f is None
            else (
                S.quantity(f, line.get("unit") or info.get("unit"), unit_si=info.get("unit"), count=vt == "count"),
                1.0,
            )
        )
    if vt == "term":
        return S.term(
            info.get("vocabulary") or f"{run.product}.{attr}", str(v).strip().upper(), str(v).strip(), "source"
        ), 1.0
    if vt == "flag":
        return S.flag(str(v).strip().upper() in ("Y", "TRUE", "1")), 1.0
    if vt == "time":  # a bare year (Biblio YEAR, Resources Reference Year) or a date
        if isinstance(v, (dt.date, dt.datetime)):
            return S.time(_epoch_date(v), None, "day"), 1.0
        n = _num(v)
        if n is not None and 1 <= n <= 9999 and float(n).is_integer():
            return S.time(dt.date(int(n), 1, 1), None, "year"), 1.0
        return S.time(None, None, "unknown", str(v).strip()), 1.0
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
            of = str(row.get(t["of_term_from"]) or "").strip().upper() or None
        ctx = [c for c in run.cols if (run.cols[c].get("part_of") == col and run.cols[c].get("as") == "note")]
        note = "; ".join(str(row[c]).strip() for c in ctx if _clean(row.get(c)) is not None) or None
        ctxc = [c for c in run.cols if (run.cols[c].get("part_of") == col and run.cols[c].get("as") == "context")]
        if ctxc and _clean(row.get(ctxc[0])) is not None and note is None:
            note = None
        run.emit(
            row,
            subj,
            kind,
            attr,
            S.term(f"{run.product}.{attr}", str(v).strip().upper(), str(v).strip(), "source"),
            col,
            line,
            of_term=of,
            original=str(v).strip(),
            note=note,
        )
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
        _position(run, row, subj, kind, col, line, attr_list[0])
        return
    if "period" in line and ("from" in line["period"] or "from_label" in line["period"]):
        _period_line(run, row, subj, kind, col, line, attr_list[0])
        return
    if line.get("unit_from") or (line.get("unit") and attr_list[0] in ("commodity_amount", "ore_amount")):
        _amount_line(run, row, subj, kind, col, line, attr_list[0])
        return
    v = run.cell(row, col)
    if v is None:
        return
    attr = attr_list[0]
    by_name = (line.get("term") or {}).get("by_name")
    if by_name and (line.get("term") or {}).get(
        "split"
    ):  # several names in one cell (layer 14 main_commodity "GOLD / COPPER")
        for i, part in enumerate(p for p in re.split(line["term"]["split"], str(v)) if p.strip()):
            vocab, code = _commodity_term_by_name(run, part)
            run.emit(
                row,
                subj,
                kind,
                attr,
                S.term(vocab or by_name, code, part.strip(), "exact" if code else "unmapped"),
                col,
                line,
                original=str(v).strip(),
                emit_key=str(i + 1),
            )
        return
    value, factor = _statement_value(run, attr, v, line, row, col, kind)
    for extra in attr_list[1:]:  # further attributes of the same cell, source-coded (layer 90 tailings containment)
        run.emit(
            row,
            subj,
            kind,
            extra,
            S.term(f"{run.product}.{extra}", str(v).strip().upper(), str(v).strip(), "source"),
            col,
            line,
            original=str(v).strip(),
        )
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
    run.emit(
        row,
        subj,
        kind,
        attr,
        value,
        col,
        line,
        original=str(v).strip(),
        note=note,
        of_term=of,
        confidence=run.conf(line)
        * (factor if line.get("overlap_as") is None and "crosswalk" in line and factor else 1.0)
        if "crosswalk" in line
        else None,
    )


def _position(run: Run, row, subj, kind, col, line, attr="position"):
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
    if not line.get("crs") and not run.mapping.defaults.get("crs") and row.get("_crs"):
        crs = row["_crs"]  # the staged geometry's own reference system when the mapping states none
    run.emit(row, subj, kind, attr, S.geometry(wkb, crs, acc, line.get("represents")), col, line, original=None)


def _period_line(run: Run, row, subj, kind, col, line, attr):
    p = line["period"]
    a = run.cell(row, p["from"]) if p.get("from") else None
    b = run.cell(row, p["to"]) if p.get("to") else None
    toy = lambda v: (
        (dt.date(int(_num(v)), 1, 1), "year") if _num(v) is not None and 1 <= _num(v) <= 9999 else (None, "unknown")
    )  # noqa: E731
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
        ma = [
            x
            for x in (("from_ma", p.get("from_ma")), ("to_ma", p.get("to_ma")))
            if x[1] and _num(run.cell(row, x[1])) is not None
        ]
        note = (
            ";".join(f"{k}={_num(run.cell(row, c)):g}" for k, c in ma) or None
        )  # ages in Ma as the publisher states them
        run.emit(
            row,
            subj,
            kind,
            attr,
            S.time(None, None, "geological", str(label).strip()),
            col,
            line,
            original=str(label),
            note=note,
            cols=[col],
        )
        return
    run.emit(row, subj, kind, attr, S.time(fa, fb, p.get("precision", "year")), col, line, original=f"{a}|{b}")
    if p.get("type") and kind in run.ent and subj in run.ent[kind]:
        run.ent[kind][subj]["period_type"] = run.ent[kind][subj].get("period_type") or p["type"]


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
    run.emit(
        row,
        subj,
        kind,
        attr,
        S.quantity(v, unit, unit_si=info.get("unit")),
        col,
        line,
        of_term=of,
        emit_key=line.get("emit_key"),
        original=str(row.get(col)).strip(),
        cols=[col] + ([line["unit_from"]] if line.get("unit_from") else []),
    )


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
            run.emit(
                row,
                subj,
                kind,
                "commodity_codes",
                S.term(f"{run.product}.commodity_code", p["code"], p["code"], "source"),
                col,
                line,
                original=str(v).strip(),
                emit_key=p["code"],
                rule="commodity_list_v1",
            )
        if "commodity" in attrs and p["code"] not in seen:
            if m is crosswalk.UNMAPPED:
                run.note_drift(stem, p["code"])
                value = S.term("commodity", None, p["code"], "unmapped")
            elif m.code is None:
                value = S.term("commodity", None, p["code"], "none")
            else:
                value = S.term(m.vocabulary, m.code, p["code"], m.predicate)
            run.emit(
                row,
                subj,
                kind,
                "commodity",
                value,
                col,
                line,
                original=str(v).strip(),
                emit_key=p["code"],
                rule="commodity_list_v1",
            )
        if "commodity_size_class" in attrs and p["size"] and p["code"] not in seen:
            sm = crosswalk.lookup(run.mapping.crosswalk_stem(line["size_crosswalk"]), p["size"], run.reg)
            of = f"commodity:{m.code}" if m is not crosswalk.UNMAPPED and m.code else f"commodity:{p['code']}"
            if sm is not crosswalk.UNMAPPED and sm.code is not None:
                run.emit(
                    row,
                    subj,
                    kind,
                    "commodity_size_class",
                    S.term(sm.vocabulary, sm.code, p["size"], sm.predicate),
                    col,
                    line,
                    original=p["token"],
                    of_term=of,
                    emit_key=p["code"],
                    rule="commodity_list_v1",
                )
        seen.add(p["code"])


def _rule_size_band(run, row, subj, kind, col, line, attrs):
    v = run.cell(row, col)
    if v is None:
        return
    pre = tuple(line.get("strip_prefix") or ())
    if " ".join(str(v).upper().split()) in {x.upper() for x in pre}:
        return  # the size word alone (150 rows of the 2017 Location): no band stated; the word repeats Deposit Size
    rule = line.get("rule", "size_band_v2")
    b = r_work.size_band(str(v), pre, 2 if rule == "size_band_v2" else 1)
    if b is None:
        run.count_unhandled(rule)
        return
    if b["qualifier"] == "eq":
        val = S.quantity(b["value"], b["unit"], "eq", "t")
    else:
        val = S.quantity(None, b["unit"], b["qualifier"], "t", vmin=b["vmin"], vmax=b["vmax"])
    run.emit(
        row, subj, kind, "main_commodity_size", val, col, line, original=str(v).strip(), provenance="derived", rule=rule
    )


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
    run.emit(
        row,
        subj,
        kind,
        "working_presence",
        S.term("working_presence", f["presence"], str(v).strip(), "exact"),
        col,
        line,
        of_term=of,
        emit_key=ek,
        original=str(v).strip(),
        rule="working_flag_v1",
    )
    if f["count"] is not None or str(v).strip().upper() != "Y":
        run.emit(
            row,
            subj,
            kind,
            "working_count",
            S.quantity(float(f["count"]), "1", count=True),
            col,
            line,
            of_term=of,
            emit_key=ek,
            original=str(v).strip(),
            rule="working_flag_v1",
        )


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
            run.emit(
                row,
                subj,
                kind,
                attr,
                S.term(f"{run.product}.{attr}", s[key].upper(), s[key], "source"),
                col,
                line,
                original=str(v).strip(),
                emit_key=line.get("emit_key"),
                rule="host_rock_split_v1",
            )


def _xw_term(run: Run, local: str, value: str, vocab_default: str):
    """(term value, of_term string) through the mapping's crosswalk `local`; unmapped is kept and listed as drift."""
    stem = run.mapping.crosswalk_stem(local)
    m = crosswalk.lookup(stem, value, run.reg)
    if m is crosswalk.UNMAPPED:
        run.note_drift(stem, value)
        return S.term(vocab_default, None, value, "unmapped"), f"{stem}:{value.upper()}"
    if m.code is None:
        return S.term(vocab_default, None, value, "none"), None
    return S.term(m.vocabulary, m.code, value, m.predicate), f"{m.vocabulary}:{m.code}"


_RULE_UNITS = {
    "cm": "{carat_measure}"
}  # the rules' CM (a gemstone measure of unknown meaning), never centimetres (mapping `units:`)


def _rule_production_date(run, row, subj, kind, col, line, attrs):
    p = line.get("period") or {}
    per = r_prod.production_period(row.get(p.get("from", col)), row.get(p["to"]) if p.get("to") else None)
    ent = run.ent.get(kind, {}).get(subj)
    if ent is not None:
        ent["period_type"] = per["period_type"]
    if per["period_type"] == "UNDATED":
        return
    run.emit(
        row,
        subj,
        kind,
        attrs[0],
        S.time(per["t_from"], per["t_to"], per["t_precision"]),
        col,
        line,
        original=f"{row.get(p.get('from', col))}|{row.get(p.get('to')) if p.get('to') else None}",
        note=per["period_type"],
        rule="production_date_v1",
        cols=[col] + ([p["to"]] if p.get("to") else []),
    )


def _rule_ore_amount(run, row, subj, kind, col, line, attrs):
    v = run.cell(row, col)
    if v is None:
        return
    a = r_prod.ore_amount(str(v))
    if a is None:
        return  # a unit alone (placeholder) or a rate: no statement, the cell is counted by the rule's measured figures
    info = _attr_info(run, attrs[0], kind) or {}
    run.emit(
        row,
        subj,
        kind,
        attrs[0],
        S.quantity(a["value"], a["unit"], unit_si=info.get("unit")),
        col,
        line,
        original=str(v).strip(),
        rule="ore_amount_v1",
    )


def _rule_production_items(run, row, subj, kind, col, line, attrs):
    v = run.cell(row, col)
    if v is None:
        return
    items, ok = r_prod.production_items(str(v), run.context.setdefault("_forms", r_prod.product_forms()))
    if not ok:
        run.count_unhandled("production_items_v1")  # unparsed memo (rules.yaml: 2 rows); the text stays in the record
        return
    xws = line.get("crosswalks") or {}
    for it in items:
        ek = str(it["index"])
        of = None
        if it["commodity"]:
            _, of = _xw_term(run, xws.get("commodity", "production_commodity"), it["commodity"], "commodity")
        if "commodity_amount" in attrs and it["amount"] is not None:
            unit = _RULE_UNITS.get(it["unit"], it["unit"])
            run.emit(
                row,
                subj,
                kind,
                "commodity_amount",
                S.quantity(it["amount"], unit, unit_si=(_attr_info(run, "commodity_amount", kind) or {}).get("unit")),
                col,
                line,
                of_term=of,
                emit_key=ek,
                original=str(v).strip(),
                note=it["commodity"],
                rule="production_items_v1",
            )
        if "product_form" in attrs and it["product_form"]:
            val, _ = _xw_term(run, xws.get("product_form", "product_form"), it["product_form"], "product_form")
            run.emit(
                row,
                subj,
                kind,
                "product_form",
                val,
                col,
                line,
                of_term=of,
                emit_key=ek,
                original=str(v).strip(),
                rule="production_items_v1",
            )
        if "recovered_grade" in attrs and it["grade"] is not None:
            run.emit(
                row,
                subj,
                kind,
                "recovered_grade",
                S.quantity(it["grade"], it["grade_unit"]),
                col,
                line,
                of_term=of,
                emit_key=ek,
                original=str(v).strip(),
                rule="production_items_v1",
            )


def _rule_resource_ore(run, row, subj, kind, col, line, attrs):
    v = run.cell(row, col)
    if v is None:
        return
    r = r_res.resource_ore(str(v))
    if r is None:
        run.count_unhandled("resource_ore_v1")
        return
    if "category" in attrs:
        run.emit(
            row,
            subj,
            kind,
            "category",
            S.term("measure_category", r["term"], r["category"], "exact" if r["term"] else "unmapped"),
            col,
            line,
            original=str(v).strip(),
            rule="resource_ore_v1",
        )
    if "ore_tonnage" in attrs and r["amount"] is not None:
        info = _attr_info(run, "ore_tonnage", kind) or {}
        run.emit(
            row,
            subj,
            kind,
            "ore_tonnage",
            S.quantity(r["amount"], r["unit"], unit_si=info.get("unit")),
            col,
            line,
            original=str(v).strip(),
            rule="resource_ore_v1",
        )


def _rule_resource_items(run, row, subj, kind, col, line, attrs):
    tcol = next(
        (
            c
            for c, ln in run.cols.items()
            if ln.get("rule") == "resource_items_v1" and "commodity_amount" in _as_list(ln.get("map"))
        ),
        None,
    )
    gcol = next(
        (
            c
            for c, ln in run.cols.items()
            if ln.get("rule") == "resource_items_v1" and "grade" in _as_list(ln.get("map"))
        ),
        None,
    )
    tv, gv = run.cell(row, tcol) if tcol else None, run.cell(row, gcol) if gcol else None
    if tv is None and gv is None:
        return
    for i, it in enumerate(r_res.resource_items(None if tv is None else str(tv), None if gv is None else str(gv)), 1):
        of = f"commodity:{it['term']}" if it["term"] else f"{run.product}.commodity:{it['commodity']}"
        if "commodity_amount" in attrs and it["amount"] is not None:
            unit = _RULE_UNITS.get(it["unit"], it["unit"])
            run.emit(
                row,
                subj,
                kind,
                "commodity_amount",
                S.quantity(it["amount"], unit),
                col,
                line,
                of_term=of,
                emit_key=str(i),
                original=str(tv).strip(),
                rule="resource_items_v1",
            )
        if "grade" in attrs and it["grade"] is not None:
            run.emit(
                row,
                subj,
                kind,
                "grade",
                S.quantity(it["grade"], it["grade_unit"]),
                col,
                line,
                of_term=of,
                emit_key=str(i),
                original=str(gv).strip(),
                note=it["grade_code"],
                rule="resource_items_v1",
            )


def _as_list(x):
    return [x] if isinstance(x, str) else list(x or [])


RULE_HANDLERS = {
    "production_date_v1": _rule_production_date,
    "ore_amount_v1": _rule_ore_amount,
    "production_items_v1": _rule_production_items,
    "resource_ore_v1": _rule_resource_ore,
    "resource_items_v1": _rule_resource_items,
    "commodity_list_v1": _rule_commodity_list,
    "size_band_v1": _rule_size_band,
    "size_band_v2": _rule_size_band,
    "working_flag_v1": _rule_working_flag,
    "host_rock_split_v1": _rule_host_rock,
}


# ---------------------------------------------------------------------------------------------------------------
# text lines

_TENURE_TYPE_PREFIX: dict[str, str] = {}


def _tenure_type_prefix(run: Run, code: str | None) -> str | None:
    """The publisher's title prefix (ML, EPM ...) whose exact crosswalk row names this tenure_type term."""
    if not _TENURE_TYPE_PREFIX:
        xw = crosswalk.load("au_qld_minocc_db.tenure_prefix")
        for label in sorted(xw.by_label):
            m = crosswalk.lookup(xw.stem, label, run.reg)
            if m.predicate == "exact" and m.code and m.code not in _TENURE_TYPE_PREFIX:
                _TENURE_TYPE_PREFIX[m.code] = label
    return _TENURE_TYPE_PREFIX.get(code) if code else None


def _template(run: Run, row, tpl: str, value=None) -> str | None:
    """`sheet100k-{value}`, `cr{CR number int}`, `{REFERENCE lower, no space}`, `{Tenure Type code}`: column values into a
    key (modifiers: int, lower, no space, code = the title prefix of the column's tenure-type term); None when any is empty."""
    out = tpl
    for expr in re.findall(r"\{([^}]+)\}", tpl):
        name, mods = expr, []
        for m in ("int", "lower, no space", "code"):
            if name.endswith(" " + m):
                name, mods = name[: -len(m) - 1], mods + [m]
        v = value if name == "value" else run.cell(row, name)
        if v is None:
            return None
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        sv = str(v).strip()
        if "int" in mods:
            n = _num(sv)
            if n is None:
                return None
            sv = str(int(n))
        if "lower, no space" in mods:
            sv = re.sub(r"\s+", "", sv).lower()
        if "code" in mods:
            m = crosswalk.lookup(run.mapping.crosswalk_stem(run.cols[name].get("crosswalk")), sv, run.reg)
            sv = _tenure_type_prefix(run, None if m is crosswalk.UNMAPPED else m.code)
            if sv is None:
                return None
        out = out.replace("{" + expr + "}", sv)
    return out


def _from_id(run: Run, rel_kind: str, rc: dict) -> str | None:
    """The subject a relation starts from, by its kind's `from` (kinds.yaml): the row's site, activity, tenure ..."""
    frm = (run.reg.kinds.get("relation_kinds", {}).get(rel_kind) or {}).get("from")
    return rc.get(frm) if frm else rc.get("row")


def add_relation(
    run: Run,
    row,
    rel_kind,
    from_id,
    to_id,
    role,
    col,
    line,
    *,
    link_rule=None,
    provenance="source",
    rule=None,
    confidence=None,
):
    rid = run.record_id(row)
    run.rel.append(
        {
            "relation_id": S.relation_id(rel_kind, from_id, to_id, role, rid),
            "relation": rel_kind,
            "from_id": from_id,
            "to_id": to_id,
            "role": role,
            "valid_from": None,
            "valid_to": None,
            "t_precision": None,
            "link_rule": link_rule or "key",
            "link_distance_m": None,
            "provenance": provenance,
            "confidence": run.conf(line or {}) if confidence is None else confidence,
            "basis": run.basis(col, rule),
            "evidence": run.evidence(row, col),
            "record_id": rid,
            "rank": "normal",
        }
    )


def _place_id(run: Run, place_kind: str, key: str) -> str:
    return f"ama://place/{run.mapping.jurisdiction}/{place_kind.lower()}/{ids.slug(key)}"


def _relate_line(run: Run, row, rc: dict, col, line) -> None:
    r = line["relate"]
    rk = r.get("kind")
    rel_kind = r["relation"]
    from_id = rc.get("row") if rk == "site" else _from_id(run, rel_kind, rc)
    if from_id is None:
        return
    role = r.get("role", run.row_spec.get("role") if rel_kind == run.row_spec.get("relation") else None)
    v = run.cell(row, col)
    if v is None:
        return
    values = [v]
    if r.get("split"):
        values = [x.strip() for x in re.split(r["split"], str(v)) if x.strip()]
    for v in values:
        to_id = None
        if rk == "site":
            native = run._native({col: v}, col)
            nulls = {str(x) for x in (r.get("null_values") or [])}
            if native is None or native in nulls or str(v).strip() in nulls:
                continue
            to_id = f"{run.ns_source_id(r['namespace'])}:{native}"
        elif rk == "place":
            pk = (
                r.get("place_kind")
                or (run.mapping.namespaces.get(r.get("namespace")) or {}).get("place_kind")
                or "OTHER"
            )
            key = _template(run, row, r["key"], v)
            if key is None:
                continue
            to_id = _place_id(run, pk, key)
            run.ent.setdefault("place", {}).setdefault(
                to_id, {"place_id": to_id, "place_kind": pk, "name": None, "code": str(v).strip()}
            )
        elif rk == "document":
            if r.get("key_rule") == "doc_ref_v1":
                x = r_doc.doc_ref(str(v), run.mapping.jurisdiction)
                if x == "unhandled":
                    run.count_unhandled("doc_ref_v1")
                    continue
                if not x:
                    continue
            else:
                key = _template(run, row, r["key"].replace("{" + col + "}", "{value}"), v)
                if key is None:
                    continue
                x = {
                    "id": f"ama://doc/{key.lower()}",
                    "system": r.get("system") or key.split("/")[1],
                    "native_ref": str(v).strip(),
                }
            to_id = x["id"]
            d = run.ent.setdefault("document", {}).setdefault(
                to_id,
                {
                    "document_id": to_id,
                    "system": x["system"],
                    "native_ref": x["native_ref"],
                    "document_type": r.get("document_type"),
                },
            )
            d["document_type"] = d.get("document_type") or r.get("document_type")
        elif rk == "tenure":
            x = r_doc.tenure_ref(str(v), run.mapping.jurisdiction)
            if x == "unhandled":
                run.count_unhandled("tenure_ref_v1")
                continue
            if not x:
                continue
            to_id = x["id"]
            run.ent.setdefault("tenure", {}).setdefault(
                to_id,
                {
                    "tenure_id": to_id,
                    "tenure_type": x["tenure_type"],
                    "type_code": x["prefix"],
                    "number": x["number"],
                    "historic": False,
                    "jurisdiction": run.mapping.jurisdiction,
                },
            )
        elif rk == "party":
            key = r_names.name_key(str(v))
            if not key:
                continue
            to_id = f"ama://party/{run.mapping.jurisdiction}/{key}"
            p = run.ent.setdefault("party", {}).setdefault(
                to_id,
                {
                    "party_id": to_id,
                    "name": None,
                    "party_kind": r_names.party_kind(str(v)),
                    "jurisdiction": run.mapping.jurisdiction,
                    "_names": {},
                },
            )
            p["_names"][str(v).strip()] = p["_names"].get(str(v).strip(), 0) + 1
        else:
            raise NotImplementedError(f"{run.product} {run.key}.{col}: relate kind {rk!r}")
        rc.setdefault(rk, to_id)
        if rk == "site":  # a working names its site: the relation runs site -> working (kinds.yaml site_working)
            add_relation(run, row, rel_kind, to_id, from_id, role, col, line, link_rule=r.get("link_rule"))
        else:
            add_relation(run, row, rel_kind, from_id, to_id, role, col, line, link_rule=r.get("link_rule"))


def _entity_line(run: Run, row, rc: dict) -> None:
    """`entity:` on a table spec: a keyed entity the row declares (Tenure), related to the row subject by `row.relation`."""
    e = run.spec["entity"]
    key = _template(run, row, e["key"])
    if key is None:
        run.count_unhandled(f"entity:{e['kind']}")
        return
    kind = e["kind"]
    if kind != "tenure":
        raise NotImplementedError(f"{run.product} {run.key}: entity kind {kind!r}")
    to_id = f"ama://tenement/{key.lower()}"
    core = e.get("core") or {}
    tt = core.get("tenure_type") or {}
    code = None
    if tt.get("crosswalk"):
        m = crosswalk.lookup(
            run.mapping.crosswalk_stem(tt["crosswalk"]), str(run.cell(row, tt["from"]) or "").strip(), run.reg
        )
        code = None if m is crosswalk.UNMAPPED else m.code
    num = run.cell(row, core.get("number")) if core.get("number") else None
    if isinstance(num, float) and num.is_integer():
        num = int(num)
    run.ent.setdefault("tenure", {}).setdefault(
        to_id,
        {
            "tenure_id": to_id,
            "tenure_type": code,
            "type_code": _tenure_type_prefix(run, code),
            "number": None if num is None else str(num),
            "historic": bool(core.get("historic", False)),
            "jurisdiction": run.mapping.jurisdiction,
        },
    )
    rc["tenure"] = to_id
    key_col = next((c for c, ln in run.cols.items() if ln.get("key") == "part"), None)
    if rc.get("site"):
        add_relation(run, row, run.row_spec["relation"], rc["site"], to_id, run.row_spec.get("role"), key_col, {})


def _text_facets(
    run: Run, row, rc: dict, subj, kind, col, line, text_value: str, tkind: str | None, facets: list[dict], attr: str
):
    """Run a text's facets: `rule` facets write derived statements and relations, `display` the text statement itself
    (`publish: false` marks it withheld from public views), `infer` nothing until a prompt version exists (SPEC-UOD 7)."""
    publish = all(f.get("publish", True) for f in facets if f.get("mode") == "display")
    for f in facets:
        if f.get("mode") != "rule":
            continue
        rule = f["rule"]
        tsubj, tkind_ = (rc.get("site"), "site") if f.get("to") == "site" else (subj, kind)
        if tsubj is None:
            continue
        if rule == "dimensions_v1":
            for a in f.get("attributes", []):
                got = measure.dimension(text_value, a[:-2], (f.get("max_valid") or {}).get(a))
                if got:
                    value, qual = got
                    run.emit(
                        row,
                        tsubj,
                        tkind_,
                        a,
                        S.quantity(value, "m", qual, "m"),
                        col,
                        line,
                        original=text_value,
                        note=qual,
                        provenance="derived",
                        rule="dimensions_v1",
                        confidence=run.conf(line) * (f.get("qualifiers") or {}).get(qual, 1.0) * 1.0,
                    )
        elif rule == "depth_phrase_v1":
            got = r_text.depth_phrase(text_value)
            if got:
                run.emit(
                    row,
                    tsubj,
                    tkind_,
                    "depth_m",
                    S.quantity(got["depth_m"], "m", None, "m"),
                    col,
                    line,
                    original=got["original"],
                    provenance="derived",
                    rule="depth_phrase_v1",
                    confidence=0.6 * run.conf(line),
                )
        elif rule == "old_tenure_v1":
            seen = set()
            for t in r_text.old_tenure(text_value, run.mapping.jurisdiction):
                if t["id"] in seen:
                    continue
                seen.add(t["id"])
                m = crosswalk.lookup("au_qld_minocc_db.tenure_prefix", t["prefix"], run.reg)
                run.ent.setdefault("tenure", {}).setdefault(
                    t["id"],
                    {
                        "tenure_id": t["id"],
                        "tenure_type": None if m is crosswalk.UNMAPPED else m.code,
                        "type_code": t["prefix"],
                        "number": t["number"],
                        "historic": True,
                        "jurisdiction": run.mapping.jurisdiction,
                    },
                )
                add_relation(
                    run,
                    row,
                    "site_tenure",
                    tsubj,
                    t["id"],
                    "historic",
                    col,
                    line,
                    provenance="derived",
                    rule="old_tenure_v1",
                )
        elif rule == "location_note_v1":
            ln = r_text.location_note(text_value)
            if ln["method"]:
                note = None if ln["accuracy_m"] is None else f"accuracy_m={ln['accuracy_m']:g}"
                run.emit(
                    row,
                    tsubj,
                    tkind_,
                    "location_method",
                    S.term("location_method", ln["method"], text_value, "exact"),
                    col,
                    line,
                    original=text_value,
                    note=note,
                    provenance="derived",
                    rule="location_note_v1",
                )
            if ln["field_checked"] is not None:
                run.emit(
                    row,
                    tsubj,
                    tkind_,
                    "field_checked",
                    S.flag(ln["field_checked"]),
                    col,
                    line,
                    original=text_value,
                    provenance="derived",
                    rule="location_note_v1",
                )
        elif rule == "mining_field_v1":
            name_ = r_text.mining_field(text_value)
            if name_:
                pk = "DRAINAGE" if "drainage" in (f.get("attributes") or []) else "MINING_FIELD"
                pid = _place_id(run, pk, r_names.name_key(name_))
                run.ent.setdefault("place", {}).setdefault(
                    pid, {"place_id": pid, "place_kind": pk, "name": name_, "code": None}
                )
                add_relation(
                    run, row, "site_place", tsubj, pid, None, col, line, provenance="derived", rule="mining_field_v1"
                )
        elif rule == "url_v1":
            u = r_text.url(text_value)
            if u:
                run.emit(
                    row,
                    tsubj,
                    tkind_,
                    "web_link",
                    S.text(u, "WEB_LINK", None),
                    col,
                    line,
                    original=text_value,
                    provenance="derived",
                    rule="url_v1",
                )
                did = f"ama://doc/{run.mapping.jurisdiction}/web/" + hashlib.sha256(u.encode()).hexdigest()[:16]
                run.ent.setdefault("document", {}).setdefault(
                    did, {"document_id": did, "system": "web", "native_ref": u, "document_type": "WEB_PAGE", "url": u}
                )
                add_relation(
                    run, row, "site_document", tsubj, did, None, col, line, provenance="derived", rule="url_v1"
                )
        else:
            raise NotImplementedError(f"{run.product} {run.key}.{col}: text rule {rule}")
    if any(f.get("mode") == "display" for f in facets) or not facets:
        run.emit(
            row,
            subj,
            kind,
            attr,
            S.text(text_value, tkind, run.mapping.defaults.get("lang", "en")),
            col,
            line,
            original=text_value,
            note=None if publish else "publish:false",
        )


def _text_line(run: Run, row, rc: dict, subj, kind, col, line):
    t = line["text"]
    v = run.cell(row, col)
    if v is None:
        return
    _text_facets(
        run,
        row,
        rc,
        subj,
        kind,
        col,
        line,
        str(v).strip(),
        t.get("kind"),
        t.get("facets") or [],
        t.get("attribute", "narrative"),
    )


def _map_grouped(run: Run, staged: pa.Table) -> None:
    """Rows that together make one value (`Text`): grouped by `group_by`, ordered by `order_by` (`_ord`), joined by
    `join_rule` (text_join_v1); the kind's facets from `facets_by_kind`. The group's record is its first row."""
    rs = run.row_spec
    if rs.get("join_rule") not in (None, "text_join_v1"):
        raise NotImplementedError(f"{run.product} {run.key}: join rule {rs.get('join_rule')}")
    rows = staged.to_pylist()
    order = rs.get("order_by") or ["_ord"]
    tcol, tline = next((c, ln) for c, ln in run.cols.items() if "text" in ln)
    t = tline["text"]
    facets_by_kind = run.spec.get(t.get("facets_by_kind")) or {}
    kcol = t.get("kind_from")
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        subj, _, _ = run.subject(row)
        gk = tuple(
            run._native(row, c) if run.cols.get(c, {}).get("key") == "subject" else str(run.cell(row, c) or "").strip()
            for c in rs["group_by"]
        )
        groups.setdefault(gk, []).append(row)
    for gk in sorted(groups, key=lambda k: tuple(x or "" for x in k)):
        grp = sorted(
            groups[gk],
            key=lambda r: tuple((r.get(c) if r.get(c) is not None else 1 << 62) for c in order) + (str(r["_row"]),),
        )
        first = grp[0]
        subj, skind, _ = run.subject(first)
        rc = {"site": subj, "row": subj}
        text_value = r_text.text_join([None if run.cell(r, tcol) is None else str(run.cell(r, tcol)) for r in grp])
        pub_kind = str(run.cell(first, kcol) or "").strip()
        run.cur_ev_rows = [str(r["_row"]) for r in grp]
        if subj is not None and text_value:
            xk = None
            kline = run.cols.get(kcol) or {}
            if kline.get("crosswalk"):
                m = crosswalk.lookup(run.mapping.crosswalk_stem(kline["crosswalk"]), pub_kind, run.reg)
                if m is crosswalk.UNMAPPED:
                    run.note_drift(run.mapping.crosswalk_stem(kline["crosswalk"]), pub_kind)
                else:
                    xk = m.code
            facets = facets_by_kind.get(pub_kind)
            if facets is None:
                run.count_unhandled(f"text_kind:{pub_kind}")
                facets = [{"mode": "display"}]
            _text_facets(
                run,
                first,
                rc,
                subj,
                skind or "site",
                tcol,
                tline,
                text_value,
                xk,
                facets,
                t.get("attribute", "narrative"),
            )
        run.cur_ev_rows = None
        for r in grp:
            ok = subj is not None and _subject_known(run, r)
            run.rec.append(
                {
                    "record_id": run.record_id(r),
                    "_row": str(r["_row"]),
                    "subject_id": subj,
                    "kind": run.kind,
                    "stage": "mapped" if ok else "staged",
                    "reason": None if ok else "no_subject",
                    "row_hash": row_hash_for(run, r),
                }
            )


# ---------------------------------------------------------------------------------------------------------------


def _subject_known(run: Run, row) -> bool:
    """False for a child row whose site is in neither release (SPEC-MODEL 7.2: relations kept, ledger reason no_subject)."""
    live, own = run.context.get("live_sites"), run.context.get("own_sites")
    sub = run.row_spec.get("subject") or {}
    if live is None or sub.get("kind") != "site" or run.kind in ("site", "working"):
        return True
    native = run._native(row, sub.get("key"))
    return native is not None and (native in live or (own is not None and native in own))


def _entity_core(run: Run, row, kind: str, ent_id: str) -> None:
    rs, rid = run.row_spec, run.record_id(row)
    if kind == "activity":
        run.ent.setdefault("activity", {})[ent_id] = {
            "activity_id": ent_id,
            "product": run.product,
            "record_id": rid,
            "emit_key": None,
            "activity_type": rs.get("activity_type"),
            "period_type": rs.get("period_type"),
            "t_from": None,
            "t_to": None,
            "t_precision": None,
            "ore_type": rs.get("ore_type"),
            "summary_of": rs.get("summary_of"),
        }
    elif kind == "measure":
        run.ent.setdefault("measure", {})[ent_id] = {
            "measure_id": ent_id,
            "product": run.product,
            "record_id": rid,
            "emit_key": None,
        }
    elif kind == "place":
        run.ent.setdefault("place", {})[ent_id] = {
            "place_id": ent_id,
            "place_kind": rs.get("place_kind"),
            "name": None,
            "code": run._native(row, rs["key"][0]),
            "parent_id": None,
        }


def _target(run: Run, line: dict, rc: dict) -> tuple[str | None, str]:
    """The subject of a `map`/`text` line: the row's entity, or the related entity named by `to:` (Biblio TITLE -> document)."""
    to = line.get("to")
    if to:
        return rc.get(to), to
    return rc.get("row"), rc.get("row_kind")


def _derive(run: Run, row, subj, kind, col, line) -> None:
    d = line.get("derive")
    if not d or subj is None:
        return
    v = run.cell(row, col)
    if d == "biblio_type_v1":
        code = r_doc.biblio_type(None if v is None else str(v))
        run.emit(
            row,
            subj,
            kind,
            "document_type",
            S.term("document_type", code, None if v is None else str(v).strip(), "exact"),
            col,
            {"dedupe": line.get("dedupe")},
            provenance="derived",
            rule="biblio_type_v1",
        )
    elif d == "reporting_code_from_year_v1":
        n = _num(v)
        code = r_res.reporting_code_from_year(None if n is None else int(n))
        run.emit(
            row,
            subj,
            kind,
            "reporting_code",
            S.term("reporting_code", code, None if v is None else str(v).strip(), "exact"),
            col,
            line,
            provenance="derived",
            rule="reporting_code_from_year_v1",
        )
    else:
        raise NotImplementedError(f"{run.product} {run.key}.{col}: derive {d}")


def map_table(
    product: str,
    table_id: str,
    staged: pa.Table,
    mapping: Mapping,
    reg: Registry | None = None,
    context: dict | None = None,
) -> MappedTable:
    """Map one staged table. `context`: {"live_sites": site numbers of the live layer, "own_sites": the 2017 database's,
    "joins": {join id: {native key: subject id}}} (the product runner builds it; absent = every subject taken as known)."""
    reg = reg or load_registry()
    run = Run(product, table_id, mapping, reg, context)
    if run.spec.get("disposition") != "map":
        return _result(run, staged, [])
    if run.kind not in ROW_KINDS:
        raise NotImplementedError(f"{product} {run.key}: row kind {run.kind!r}")
    if run.row_spec.get("group_by"):
        _map_grouped(run, staged)
        return _result(run, staged, [])
    rows = staged.to_pylist()
    for row in rows:
        subj, skind, ns = run.subject(row)
        rc: dict = {}
        if run.kind in ("site", "working"):
            if subj is not None:
                _core(run, row, subj, run.kind, ns)
                for k, v in (run.row_spec.get("constants") or {}).items():  # layer 62 working_type
                    run.emit(row, subj, run.kind, k, S.term(k, str(v), str(v), "exact"), None, {}, provenance="source")
                if run.kind == "site" and ns != run.ns_default and run.context.get("live_sites") is not None:
                    # a site only in this release (SPEC-MODEL 7.2): attach-only namespace, not in the current release, an
                    # alias same_as the live namespace's id for the day the site returns
                    keycol = run.row_spec["key"][0]
                    run.emit(row, subj, "site", "in_current_release", S.flag(False), keycol, {}, provenance="derived")
                    add_relation(
                        run,
                        row,
                        "site_site",
                        subj,
                        f"{run.ns_source_id(run.ns_default)}:{run._native(row, keycol)}",
                        "same_as",
                        keycol,
                        {},
                        link_rule="key",
                    )
            rc = {run.kind: subj, "row": subj, "row_kind": run.kind}
        elif run.kind in ("activity", "measure"):
            ent = run.record_id(row).replace("ama://record/", f"ama://{run.kind}/", 1)
            _entity_core(run, row, run.kind, ent)
            rc = {"site": subj, run.kind: ent, "row": ent, "row_kind": run.kind}
            if subj is not None:
                add_relation(
                    run,
                    row,
                    run.row_spec["relation"],
                    subj,
                    ent,
                    run.row_spec.get("role"),
                    (run.row_spec.get("subject") or {}).get("key"),
                    {},
                )
        elif run.kind == "place":
            ns = run.row_spec.get("namespace")
            pk = run.row_spec.get("place_kind") or (mapping.namespaces.get(ns) or {}).get("place_kind") or "OTHER"
            native = run._native(row, run.row_spec["key"][0])
            key = native if ns else f"{product}-{run.tseg}-{native}"
            subj = _place_id(run, pk, key) if native is not None else None
            if subj is not None:
                _entity_core(run, row, "place", subj)
                run.ent["place"][subj]["place_kind"] = pk
            rc = {"place": subj, "row": subj, "row_kind": "place"}
        else:  # statements, link
            rc = {skind or "site": subj, "row": subj, "row_kind": skind or "site"}
            if run.spec.get("entity") and subj is not None:
                _entity_line(run, row, rc)
        # relate lines first: a `to:` line needs the entity its row relates to
        for col, line in run.cols.items():
            if line_disposition(line)[0] == "relate":
                _relate_line(run, row, rc, col, line)
        for col, line in run.cols.items():
            d = line_disposition(line)[0]
            if d not in ("map", "text"):
                continue
            tsubj, tkind = _target(run, line, rc)
            if tsubj is None:
                continue
            if d == "map":
                _map_line(run, row, tsubj, tkind, col, line)
                _derive(run, row, tsubj, tkind, col, line)
            else:
                _text_line(run, row, rc, tsubj, tkind, col, line)
        ok = rc.get("row") is not None and _subject_known(run, row)
        run.rec.append(
            {
                "record_id": run.record_id(row),
                "_row": str(row["_row"]),
                "subject_id": rc.get("row") if run.kind not in ("activity", "measure") else subj,
                "kind": run.kind,
                "stage": "mapped" if ok else "staged",
                "reason": None if ok else "no_subject",
                "row_hash": row_hash_for(run, row),
            }
        )
    return _result(run, staged, rows)


def row_hash_for(run: Run, row) -> str:
    return row_hash(
        staged_record(row, run.row_spec.get("key", ["objectid"])[0] if run.kind in ("site", "working") else "_row")
    )


def staged_record(row: dict, native_col: str) -> dict:
    """A staged row in the shape bronze keeps (`{id, geometry, properties}`), the input format-1 mappings read."""
    props = {
        k: (int(v.timestamp() * 1000) if isinstance(v, dt.datetime) else v)  # bronze keeps dates as epoch milliseconds
        for k, v in row.items()
        if k not in ADDED_COLUMNS and not k.endswith("__raw")
    }
    lon, lat = row.get("_lon"), row.get("_lat")
    return {"id": str(row.get(native_col)), "geometry": [lon, lat] if lon is not None else None, "properties": props}


def _core(run: Run, row, subj, kind, ns):
    """The core row of a site or working (kinds.yaml): preferred name, status, position, plus bookkeeping."""
    key = run.row_spec["key"][0]
    core = {
        "namespace": run.ns_source_id(ns),
        "native_id": run._native(row, key),
        "product": run.product,
        "record_id": run.record_id(row),
    }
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
    # a party's name is the most frequent spelling (ties: the first in sort order); set before the entity tables are
    # built from run.ent, or every party is written with a null name
    for p in (run.ent.get("party") or {}).values():
        names_ = p.pop("_names", {})
        if names_:
            p["name"] = sorted(names_.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    ents = {}
    for k, d in run.ent.items():
        schema = S.entity_schema(k, run.reg)
        key = schema.names[0]
        ents[k] = S.table([{n: r.get(n) for n in schema.names} for r in d.values()], schema, [key])
    rec_schema = S.RECORD.append(pa.field("row_hash", pa.string()))
    return MappedTable(
        run.product,
        run.key,
        S.table(run.stm, S.STATEMENT, S.STATEMENT_KEY),
        ents,
        S.table(run.rel, S.RELATION, S.RELATION_KEY),
        S.table(run.rec, rec_schema, ["record_id"]),
        run.unhandled,
        run.drift,
    )


# ===============================================================================================================
# products: every table of a product, overlap and precedence (SPEC-MODEL 3.2, 7.2), checks, corrections, canonical

QUEENSLAND = ("au_qld_miningresources", "au_qld_abandonedmines", "au_qld_minocc_db")


def stage_manifest(product: str) -> dict:
    return json.loads((config.ROOT / "data" / "manifests" / "stage" / f"{product}.json").read_text())


def read_staged(product: str, table_id: str, manifest: dict | None = None) -> pa.Table:
    """A staged table from the local stage layer (git-ignored)."""
    import pyarrow.parquet as pq

    man = manifest or stage_manifest(product)
    t = man["tables"][table_id]
    d = config.ROOT / "stage" / product / t["dir"]
    files = sorted(d.glob("part-*.parquet"))
    if not files:
        raise FileNotFoundError(f"{product}/{table_id} is not staged here ({d})")
    return pa.concat_tables([pq.read_table(f) for f in files])


def _sort(t: pa.Table, key: list[str]) -> pa.Table:
    import pyarrow.compute as pc

    if not t.num_rows:
        return t
    keys = pa.table({k: t.column(k).cast(pa.string()) for k in key})
    return t.take(pc.sort_indices(keys, sort_keys=[(k, "ascending") for k in key]))


def patch_statements(t: pa.Table, select, fn) -> pa.Table:
    """Apply `fn(list of statement dicts)` to the rows `select(table) -> bool mask` picks; the rest are untouched.
    Statement ids are recomputed (a former name changes its value), and the table is re-sorted."""
    import pyarrow.compute as pc

    if not t.num_rows:
        return t
    mask = select(t)
    sel = t.filter(mask).to_pylist()
    if not sel:
        return t
    fn(sel)
    for st in sel:
        vt = st["value_type"]
        cols = {k: st.get(k) for k in S.FAMILIES[S.FAMILY_OF[vt]]}
        st["statement_id"] = S.statement_id(st["record_id"], st["attribute"], st["emit_key"], st["of_term"], vt, cols)
    rest = t.filter(pc.invert(mask))
    return _sort(pa.concat_tables([rest, pa.Table.from_pylist(sel, schema=S.STATEMENT)]), S.STATEMENT_KEY)


def _attr_mask(attrs, kind: str | None = None):
    import pyarrow.compute as pc

    def f(t):
        m = pc.is_in(t.column("attribute").cast(pa.string()), pa.array(sorted(attrs)))
        if kind:
            m = pc.and_(m, pc.equal(t.column("subject_kind").cast(pa.string()), kind))
        return pc.fill_null(m, False)

    return f


def _point(wkb):
    g = shapely.from_wkb(wkb)
    p = g if g.geom_type == "Point" else g.representative_point()
    return p.x, p.y


def _metres(a, b) -> float:
    import math

    (x1, y1), (x2, y2) = a, b
    k = math.pi / 180
    dx = (x2 - x1) * k * math.cos((y1 + y2) / 2 * k)
    return 6371008.8 * math.hypot(dx, (y2 - y1) * k)


def same_value(a: dict, b: dict, term_norm=None) -> bool:
    """Two statements say the same thing (overlap corroboration, SPEC-MODEL 7.2). `term_norm(statement)` maps a term
    of another vocabulary to a common code (the live layer's commodity codes against the 2017 commodity names)."""
    vt = a["value_type"]
    if vt != b["value_type"]:
        return False
    if vt == "term" and term_norm is not None and a["term_vocab"] != b["term_vocab"]:
        return term_norm(a) is not None and term_norm(a) == term_norm(b)
    if vt == "name":
        return a["n_folded"] == b["n_folded"]
    if vt == "term":
        return (a["term_code"] or (a["term_source_code"] or "").upper()) == (
            b["term_code"] or (b["term_source_code"] or "").upper()
        )
    if vt in ("quantity", "count"):
        f = lambda s: tuple(None if s[k] is None else round(float(s[k]), 6) for k in ("q_value", "q_min", "q_max"))  # noqa: E731
        return f(a) == f(b)
    if vt == "text":
        return " ".join((a["x_text"] or "").upper().split()) == " ".join((b["x_text"] or "").upper().split())
    if vt == "time":
        return (a["t_from"], a["t_to"], a["t_label"]) == (b["t_from"], b["t_to"], b["t_label"])
    if vt == "geometry":
        return _metres(_point(a["g_wkb_wgs84"]), _point(b["g_wkb_wgs84"])) <= 10.0
    if vt == "flag":
        return a["b_value"] == b["b_value"]
    return S.canonical_value(vt, a) == S.canonical_value(vt, b)


def apply_overlap(
    spec: dict, mt: MappedTable, live: pa.Table, former_attrs: set[str], term_norm=None
) -> tuple[MappedTable, dict]:
    """`newer_release_wins`: a statement of an older release on a subject the newer one also describes, for an overlap
    attribute: equal to a newer statement (same subject, attribute, of_term) -> stays normal (corroboration); different
    -> deprecated, `superseded:<product>/<table>`, except names of an `overlap_as: former` line, which become former
    names. No newer statement -> stays normal (the older release fills)."""
    if spec.get("rule") != "newer_release_wins":
        raise NotImplementedError(f"overlap rule {spec.get('rule')}")
    attrs = set(spec["attributes"])
    reason = f"superseded:{spec['with']['product']}/{spec['with']['table']}"
    newer: dict[tuple, list[dict]] = collections.defaultdict(list)
    for st in live.filter(_attr_mask(attrs, "site")(live)).to_pylist():
        if st["rank"] != "deprecated":
            newer[(st["subject_id"], st["attribute"], st["of_term"])].append(st)
    tally = collections.Counter()

    def fn(rows):
        for st in rows:
            comp = newer.get((st["subject_id"], st["attribute"], st["of_term"]))
            if not comp:
                tally[f"{st['attribute']}:alone"] += 1
                continue
            if any(same_value(st, c, term_norm) for c in comp):
                tally[f"{st['attribute']}:agree"] += 1
                continue
            tally[f"{st['attribute']}:differ"] += 1
            if st["attribute"] in former_attrs and st["value_type"] == "name":
                st["n_kind"], st["reason"] = "former", reason
            else:
                st["rank"], st["reason"] = "deprecated", reason

    stm = patch_statements(mt.statements, _attr_mask(attrs, "site"), fn)
    return dataclasses.replace(mt, statements=stm), dict(sorted(tally.items()))


@dataclasses.dataclass
class ProductResult:
    product: str
    tables: dict[str, MappedTable]
    checks: dict
    overlap: dict


def site_numbers(t: pa.Table, col: str) -> set[str]:
    out = set()
    for v in t.column(col).to_pylist():
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        if isinstance(v, float):
            if v != v:
                continue
            v = int(v)
        s = str(v).strip()
        out.add(str(int(s)) if re.fullmatch(r"0*\d+", s) else s)
    return out


def queensland_context(reg: Registry | None = None) -> dict:
    """Subject resolution inputs (SPEC-MODEL 7.2) and join maps (layers 44, 60 to layer 45)."""
    ctx: dict = {"joins": {}}
    try:
        ctx["live_sites"] = site_numbers(read_staged("au_qld_miningresources", "12"), "site_no")
    except (FileNotFoundError, KeyError):
        pass
    try:
        man = stage_manifest("au_qld_minocc_db")
        loc = next(t for t in man["tables"] if table_key(t) == "Location")
        ctx["own_sites"] = site_numbers(read_staged("au_qld_minocc_db", loc, man), "SITE_NO")
    except (FileNotFoundError, KeyError, StopIteration):
        pass
    try:
        t45 = read_staged("au_qld_abandonedmines", "45")
        jm: dict[str, str] = {}
        for oid, fid in sorted(
            zip(t45.column("objectid").to_pylist(), t45.column("feature_id").to_pylist()),
            key=lambda x: (x[0] is None, x[0]),
        ):
            if fid is None or oid is None or not str(fid).strip():
                continue
            k = str(fid).strip()
            k = str(int(k)) if re.fullmatch(r"0*\d+", k) else k
            jm.setdefault(
                k, f"au_qld_mineopenings:{int(oid)}"
            )  # a repeated Shaft ID (2 pairs) names the smallest objectid
        ctx["joins"]["vent_opening"] = jm
        ctx["joins"]["remediation_opening"] = jm
    except (FileNotFoundError, KeyError):
        pass
    return ctx


def map_product(
    product: str,
    reg: Registry | None = None,
    context: dict | None = None,
    live: dict[str, MappedTable] | None = None,
    tables: list[str] | None = None,
    premapped: dict[str, MappedTable] | None = None,
) -> ProductResult:
    """Map every staged table of a product with a `map` disposition, then overlap, checks and corrections."""
    from . import checks as C
    from . import mapping2

    reg = reg or load_registry()
    mapping = mapping2.load(product)
    man = stage_manifest(product)
    ctx = context if context is not None else ({} if premapped is not None else queensland_context(reg))
    out: dict[str, MappedTable] = dict(premapped or {})
    for tid in [] if premapped is not None else sorted(man["tables"]):
        if tables is not None and table_key(tid) not in tables:
            continue
        try:
            key, spec = mapping.spec_for(tid)
        except mapping2.MappingError:
            continue
        if spec.get("disposition") != "map":
            continue
        out[key] = map_table(product, tid, read_staged(product, tid, man), mapping, reg, ctx)
    overlap_report = {}
    for spec in mapping.raw.get("overlap") or []:
        w = spec["with"]
        newer = (live or {}).get(f"{w['product']}/{w['table']}")
        if newer is None:
            continue
        wm = mapping2.load(w["product"])
        stem = wm.crosswalks.get("commodity_code")

        def term_norm(st, stem=stem, reg=reg):
            """A commodity term of either release as our commodity code (live codes through the crosswalk)."""
            if st["term_vocab"] == "commodity":
                return st["term_code"]
            if stem and st["term_source_code"]:
                m = crosswalk.lookup(stem, str(st["term_source_code"]).strip().upper(), reg)
                return None if m is crosswalk.UNMAPPED else m.code
            return None

        for key, mt in list(out.items()):
            if mapping.tables[key].get("row", {}).get("kind") != "site":
                continue  # overlap is between the two releases' site records; narrative readings of other tables do not compete
            former = {
                ln["map"]
                for ln in (mapping.tables[key].get("columns") or {}).values()
                if ln.get("overlap_as") == "former" and isinstance(ln.get("map"), str)
            }
            out[key], overlap_report[key] = apply_overlap(spec, mt, newer.statements, former, term_norm)
    # checks bound by the tables (SPEC-MODEL 6.8)
    rules = reg.rules
    rep: dict = {}
    for key, mt in list(out.items()):
        for cid in mapping.tables[key].get("checks") or []:
            if cid == "period_order_v1":
                acts = (
                    mt.entities.get("activity") and {r["activity_id"]: r for r in mt.entities["activity"].to_pylist()}
                ) or {}
                res = {}
                stm = patch_statements(
                    mt.statements,
                    _attr_mask({"period"}, "activity"),
                    lambda rows: res.update(
                        C.period_order_v1(rows, rules[cid].get("on_fail", {}), _release_year(mapping), acts)
                    ),
                )
                ents = dict(mt.entities)
                if acts:
                    ents["activity"] = S.table(list(acts.values()), S.entity_schema("activity", reg), ["activity_id"])
                out[key] = dataclasses.replace(mt, statements=stm, entities=ents)
                rep[f"{key}:{cid}"] = res
            elif cid == "totals_reconcile_v1":
                prod_mt = out.get("Production")
                if prod_mt is None:
                    continue
                stm = (
                    pa.concat_tables([mt.statements, prod_mt.statements])
                    .filter(
                        _attr_mask({"commodity_amount", "ore_amount"}, "activity")(
                            pa.concat_tables([mt.statements, prod_mt.statements])
                        )
                    )
                    .to_pylist()
                )
                acts = {r["activity_id"]: r for x in (mt, prod_mt) for r in x.entities["activity"].to_pylist()}
                site_of = {
                    r["to_id"]: r["from_id"]
                    for x in (mt, prod_mt)
                    for r in x.relations.to_pylist()
                    if r["relation"] == "site_activity"
                }
                rep[f"{key}:{cid}"] = C.totals_reconcile_v1(stm, acts, site_of)
            elif cid == "depth_consistency_v1":
                pass  # across products (run_products)
            else:
                rep[f"{key}:{cid}"] = "not run here"
    # corrections last
    corr = C.load_corrections()
    if corr:
        for key, mt in list(out.items()):
            subs = {c["subject"] for c in corr}
            mask = lambda t: pa.compute.fill_null(
                pa.compute.is_in(t.column("subject_id"), pa.array(sorted(subs))), False
            )  # noqa: E731
            out[key] = dataclasses.replace(
                mt,
                statements=patch_statements(
                    mt.statements,
                    mask,
                    lambda rows: C.apply_corrections(
                        rows, corr, lambda c: values.basis_key({"kind": "correction", "id": c["id"]})
                    ),
                ),
            )
    return ProductResult(product, out, rep, overlap_report)


def run_products(
    products=QUEENSLAND,
    reg: Registry | None = None,
    write: bool = True,
    store=None,
    premapped: dict[str, dict[str, MappedTable]] | None = None,
) -> dict[str, ProductResult]:
    """Map the products in order (the live layer first, so the older release's overlap can read it), run the
    cross-product check `depth_consistency_v1`, and write the canonical layer."""
    from . import checks as C
    from . import mapping2

    reg = reg or load_registry()
    ctx = queensland_context(reg) if premapped is None else {}
    results: dict[str, ProductResult] = {}
    live: dict[str, MappedTable] = {}
    for p in products:
        res = map_product(p, reg, ctx, live, premapped=None if premapped is None else premapped.get(p, {}))
        results[p] = res
        for k, mt in res.tables.items():
            live[f"{p}/{k}"] = mt
    # depth_consistency_v1 over site depths of every product; releases linked by `overlap` are one publisher
    rules = reg.rules
    pub = {}
    for p in products:
        for spec in mapping2.load(p).raw.get("overlap") or []:
            pub[p] = pub.get(spec["with"]["product"], spec["with"]["product"])
    dims = {"depth_m", "length_m", "width_m"}
    sel = [(p, k) for p, r in results.items() for k in r.tables]
    allrows: list[dict] = []
    for p, k in sel:
        t = results[p].tables[k].statements
        allrows += t.filter(_attr_mask(dims, "site")(t)).to_pylist() if t.num_rows else []
    rep = C.depth_consistency_v1(allrows, rules["depth_consistency_v1"].get("on_fail", {}), pub)
    failed = {r["statement_id"]: r for r in allrows if "depth_consistency_v1" in (r.get("checks_failed") or [])}
    if failed:
        for p, k in sel:
            mt = results[p].tables[k]

            def fn(rows, failed=failed):
                for st in rows:
                    if st["statement_id"] in failed:
                        st.update(
                            {
                                f: failed[st["statement_id"]][f]
                                for f in ("rank", "reason", "confidence", "checks_failed")
                            }
                        )

            results[p].tables[k] = dataclasses.replace(
                mt, statements=patch_statements(mt.statements, _attr_mask({"depth_m"}, "site"), fn)
            )
    for p in products:
        results[p].checks["depth_consistency_v1"] = rep
    if write:
        write_canonical(results, store)
    return results


def _merge_entities(tables: list[pa.Table], key: str) -> pa.Table:
    """Keyed entities written per jurisdiction, merged across products: one row per key, the first non-null value of
    each column in (product, table) order."""
    rows: dict[str, dict] = {}
    for t in tables:
        for r in t.to_pylist():
            cur = rows.get(r[key])
            if cur is None:
                rows[r[key]] = r
            else:
                for k, v in r.items():
                    if cur.get(k) is None and v is not None:
                        cur[k] = v
    schema = tables[0].schema
    return S.table(list(rows.values()), schema, [key])


def canonical_files(results: dict[str, ProductResult], jurisdiction: str = "au-qld") -> dict[str, pa.Table]:
    """{path under the canonical layer: table} (SPEC-MODEL 2.3)."""
    files: dict[str, pa.Table] = {}
    keyed: dict[str, list[pa.Table]] = collections.defaultdict(list)
    plural = {"site": "sites", "working": "workings", "activity": "activities", "measure": "measures"}
    for p, res in results.items():
        per: dict[str, list[pa.Table]] = collections.defaultdict(list)
        rels = []
        for k, mt in sorted(res.tables.items()):
            seg = ids.table_segment(k)
            files[f"statements/{p}/{seg}.parquet"] = mt.statements
            files[f"records/{p}/{seg}.parquet"] = mt.records
            rels.append(mt.relations)
            for kind, t in mt.entities.items():
                (per if kind in plural else keyed)[kind].append(t)
        for kind, ts in per.items():
            schema = ts[0].schema
            key = schema.names[0]
            files[f"{plural[kind]}/{p}.parquet"] = _sort(pa.concat_tables(ts), [key])
        if rels:
            files[f"relations/{p}.parquet"] = _sort(pa.concat_tables(rels), S.RELATION_KEY)
    names = {"party": "parties", "tenure": "tenures", "document": "documents", "place": "places"}
    for kind, ts in keyed.items():
        files[f"{names[kind]}/{jurisdiction}.parquet"] = _merge_entities(ts, ts[0].schema.names[0])
    return files


def write_canonical(results: dict[str, ProductResult], store=None) -> dict[str, int]:
    """Write the canonical layer (never git). Returns {path: rows}."""
    from .. import store as store_mod

    st = store or store_mod.open_store()
    out = {}
    for path, t in sorted(canonical_files(results).items()):
        st.write(f"ama://canonical/{path}", S.to_parquet_bytes(t))
        out[path] = t.num_rows
    return out
