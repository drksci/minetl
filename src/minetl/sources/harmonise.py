"""Harmonise: a source's tables, read through its format-2 mapping, become statements and features (D149, D163).

One interpreter for every source (PLATFORM 3.3). A mapping (`catalog/mappings/<stem>.yaml`) has `tables:`, each with a
`row:` kind and a disposition for its columns; `harmonise` reads every table the source holds through it:

* rows **about a site** (`row: {kind: site}`, and any row whose `subject` is a site: activities, measures, links,
  statements) become statements (`statements.py`), the subject being `(namespace, key)`: the row's namespace and its key, `int_text`.
  A `site` row is a record of the site in that source; which records are one site is the registry's to say
  (`registry/sites.py`), from the keys (`relate: {kind: site, relation: same_as}`) and the catalogue's rules.
* rows **of a feature** (`kind: working`, `kind: place`, and `statements` about a working) become feature rows and the
  links they state (`features.py`), resolved against the registry by the harmonise job.

Nothing here reads the network or a clock. A value the mapping cannot place is not guessed: an unmapped publisher word
is counted as drift (`Result.drift`), a value a rule does not handle is counted as unhandled, and a column or table
whose rule is not built yet is listed as deferred with its reason (`Result.coverage`). The same inputs give the same
statements, in the same order.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow and shapely ship partial types)
import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, cast

import pyarrow as pa

from minetl.core import rules
from minetl.core.keys import int_text
from minetl.core.measure import DIMENSIONS_V1, dimension
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.features import FeatureResult, feature_point, harmonise_features, table_spec
from minetl.sources.statements import StatementBuilder
from minetl.sources.values import (
    Tracker,
    as_day,
    as_float,
    as_text,
    as_year,
    first_number,
    is_null,
    parts,
    term,
)

Row = dict[str, Any]
Spec = dict[str, Any]

# Rules and columns the interpreter does not execute yet. The table or column is listed as deferred.
DEFERRED_TABLE_RULES = frozenset(
    {"production_date_v1", "ore_amount_v1", "production_items_v1", "resource_ore_v1", "resource_items_v1"}
)
DEFERRED_COLUMN_RULES = frozenset({"size_band_v2", "size_band_v1"})
DISPOSITIONS = ("harmonised", "excluded", "part_of", "key", "deferred", "absent", "unlisted")
SITE_STATUS = "site_status"


@dataclass
class TableCoverage:
    table: str
    rows: int = 0
    statements: int = 0
    columns: dict[str, str] = field(default_factory=lambda: {})  # column -> disposition
    deferred_reason: str | None = None


@dataclass
class Result:
    statements: pa.Table
    coverage: list[TableCoverage]
    drift: dict[str, Counter[str]]  # crosswalk or vocabulary -> publisher value -> rows with no term
    unhandled: dict[str, Counter[str]]  # rule -> value -> rows the rule did not handle
    features: FeatureResult | None = None  # the source's feature rows and the links they state, when it has any


def about_sites(spec: Spec) -> bool:
    """True when a table's rows say something about a site (statements): a record of the site (`kind: site`), or a row
    whose subject is one (activities, measures, links, statements). False when its rows are features."""
    row = cast("Spec", spec.get("row") or {})
    return row.get("kind") == "site" or cast("Spec", row.get("subject") or {}).get("kind") == "site"


def site_tables(mapping: Spec) -> tuple[str, ...]:
    """The tables whose rows are records of a site in the source (`row: {kind: site}`)."""
    names = cast("dict[str, Spec]", mapping.get("tables") or {})
    return tuple(n for n in names if cast("Spec", table_spec(mapping, n).get("row") or {}).get("kind") == "site")


def site_namespaces(mapping: Spec, source_id: str) -> tuple[str, ...]:
    """The namespaces the mapping's site tables list records in."""
    out: list[str] = []
    for n in site_tables(mapping):
        ns = str(cast("Spec", table_spec(mapping, n)["row"]).get("namespace") or source_id)
        if ns not in out:
            out.append(ns)
    return tuple(out)


# ---------------------------------------------------------------------------------------------------------------
# the statement half: rows about a site


def _template(text: str, row: Row, value: object) -> str | None:
    """`field-{FIELD_ID}`, `{REFERENCE lower, no space}`, `cr{CR number int}`, `{identifier tail}`, `{value}`; None when
    a part is empty. `int` keeps every digit; `tail` the digits at the end (the number of a URI)."""
    missing = False

    def sub(m: re.Match[str]) -> str:
        nonlocal missing
        name, _, mods = m.group(1).partition(" lower, no space")
        mode = ""
        for suffix in (" int", " tail"):
            if name.endswith(suffix):
                name, mode = name[: -len(suffix)], suffix.strip()
        v = value if name == "value" else row.get(name)
        t = as_text(v)
        if t is None:
            missing = True
            return ""
        if mode == "int":
            digits = re.sub(r"\D", "", t)
            if not digits:
                missing = True
                return ""
            return str(int(digits))
        if mode == "tail":
            found = re.search(r"(\d+)\D*$", t)
            if not found:
                missing = True
                return ""
            return str(int(found.group(1)))
        if mods is not None and m.group(1).endswith(" lower, no space"):
            return t.lower().replace(" ", "")
        return t

    out = re.sub(r"\{([^}]+)\}", sub, text)
    return None if missing else out


def _name_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


_TENURE = re.compile(r"\s*([A-Z]+)\s*(\d+)\s*")


def _lines(line: Any) -> list[Spec]:
    """A column's specs: one, or a list when one publisher column states several things."""
    if isinstance(line, list):
        return [cast("Spec", x) for x in cast("list[Any]", line) if isinstance(x, dict)]
    return [cast("Spec", line)] if isinstance(line, dict) else []


class Format2:
    """The interpreter of one format-2 mapping over the tables of one source: the rows about a site."""

    def __init__(
        self, mapping: Spec, source_id: str, retrieved_at: datetime, vocabs: Vocabularies, crs: str | None = None
    ) -> None:
        self.mapping = mapping
        self.source_id = source_id
        self.vocabs = vocabs
        self.builder = StatementBuilder(source_id, int(mapping.get("mapping_version", 1)), retrieved_at)
        self.tracker = Tracker()
        self.crosswalks = cast("dict[str, str]", mapping.get("crosswalks") or {})
        defaults = cast("Spec", mapping.get("defaults") or {})
        self.crs = str(defaults.get("crs") or crs or "EPSG:4283")
        self.null_values = [v for v in cast("list[Any]", defaults.get("null_values") or []) if str(v).strip()]
        self.coverage: list[TableCoverage] = []

    # -- helpers ------------------------------------------------------------------------------------------------

    def xw(self, local: str) -> str:
        return self.crosswalks.get(local, local)

    def term_statement(
        self,
        ctx: _Ctx,
        column: str,
        attribute: str,
        value: object,
        *,
        local: str | None = None,
        vocab: str | None = None,
        by_name: bool = False,
        emit_key: str | None = None,
        of_term: str | None = None,
        source_coded: bool = False,
        note: str | None = None,
    ) -> None:
        text = as_text(value)
        if text is None:
            return
        if source_coded:
            ctx.emit(
                column,
                attribute,
                "term",
                emit_key=emit_key,
                of_term=of_term,
                note=note,
                term_vocab=vocab or attribute,
                term_code=text,
                term_match="source_coded",
                text=text,
            )
            return
        if by_name and vocab:
            code = self.vocabs.get(vocab).by_name(text)
            if code is None:
                self.tracker.note_drift(f"{vocab}.by_name", text)
                return
            ctx.emit(
                column,
                attribute,
                "term",
                emit_key=emit_key,
                of_term=of_term,
                note=note,
                term_vocab=vocab,
                term_code=code,
                term_match="by_name",
                text=text,
            )
            return
        m, _ = term(self.vocabs, self.tracker, self.xw(local) if local else None, vocab, text)
        if m is None or m.code is None:
            return  # drift is counted; a statement with no term would not be a value of the vocabulary
        ctx.emit(
            column,
            attribute,
            "term",
            confidence=m.confidence,
            emit_key=emit_key,
            of_term=of_term,
            note=note,
            term_vocab=m.vocabulary,
            term_code=m.code,
            term_match=m.predicate,
            text=text,
        )

    # -- one table ----------------------------------------------------------------------------------------------

    def run_table(self, name: str, spec: Spec, table: pa.Table) -> None:
        cov = TableCoverage(name, rows=table.num_rows)
        self.coverage.append(cov)
        columns = cast("dict[str, Any]", spec.get("columns") or {})
        deferred = sorted(
            {
                str(s.get("rule"))
                for line in columns.values()
                for s in _lines(line)
                if s.get("rule") in DEFERRED_TABLE_RULES
            }
        )
        if deferred:
            cov.deferred_reason = f"rules not built yet: {', '.join(deferred)}"
            for col in columns:
                cov.columns[col] = "deferred"
            return
        present = set(table.column_names)
        rowspec = cast("Spec", spec["row"])
        subject = cast("Spec", rowspec.get("subject") or {})
        namespace = str(
            (rowspec.get("namespace") if rowspec.get("kind") == "site" else subject.get("namespace"))
            or rowspec.get("namespace")
            or self.source_id
        )
        keycol = next(
            (c for c, line in columns.items() for s in _lines(line) if s.get("key") in ("subject", "native_id")),
            None,
        )
        if keycol is None:
            keycol = str(cast("list[str]", rowspec.get("key") or ["SITE_NO"])[0])
        rows: list[Row] = table.to_pylist()
        for col, line in columns.items():
            cov.columns[col] = self._disposition(line, col in present)
        for col in table.column_names:
            cov.columns.setdefault(col, "unlisted")
        if rowspec.get("group_by"):
            self._text_groups(name, spec, rows, keycol, namespace, cov)
        else:
            constants = cast("Spec", rowspec.get("constants") or {})
            key_template = cast("str | None", rowspec.get("key_template"))
            for i, row in enumerate(rows):
                # `key_template: "{identifier tail}"`: the number at the end of a URI the publisher keys its rows by
                key = int_text(_template(key_template, row, None) if key_template else row.get(keycol))
                if key is None:
                    continue
                ctx = _Ctx(self, name, i, namespace, key, row, rowspec)
                for col, line in columns.items():
                    if col in present:
                        for s in _lines(line):
                            self._column(ctx, col, s, cov)
                self._position(ctx, columns)
                for attribute, code in constants.items():
                    self._constant(ctx, str(attribute), code)
                entity = cast("Spec", spec.get("entity") or {})
                if entity.get("kind") == "tenure":
                    self._tenure(ctx, columns)
        cov.statements = self.builder.per_table[name]

    @staticmethod
    def _disposition(line: Any, present: bool) -> str:
        if not present:
            return "absent"
        specs = _lines(line)
        if len(specs) != 1:
            return "harmonised"
        spec = specs[0]
        if "exclude" in spec:
            return "excluded"
        if "part_of" in spec:
            return "part_of"
        if spec.get("key") in ("subject", "native_id", "group", "part"):
            return "key"
        if spec.get("rule") in DEFERRED_COLUMN_RULES:
            return "deferred"
        return "harmonised"

    def _constant(self, ctx: _Ctx, attribute: str, code: object) -> None:
        """`row: {constants: {site_kind: MINE}}`: a term every row of the table states, by the mapping's reading."""
        own = self.vocabs.get(attribute).code(str(code))
        if own is None:
            self.tracker.note_drift(f"{attribute}.constant", code)
            return
        ctx.emit(
            "(table)",
            attribute,
            "term",
            basis=f"every row of table {ctx.table}",
            term_vocab=attribute,
            term_code=own,
            term_match="constant",
        )

    def _position(self, ctx: _Ctx, columns: dict[str, Any]) -> None:
        for col, line in columns.items():
            for spec in _lines(line):
                if spec.get("map") != "position":
                    continue
                if spec.get("geometry"):
                    point = feature_point(ctx.row.get(col))
                    if point is None:
                        return
                    lon, lat = point
                else:
                    lat, lon = as_float(ctx.row.get(col)), as_float(ctx.row.get(str(spec["lon"])))
                    if lat is None or lon is None:
                        return
                accuracy = spec.get("accuracy_m")
                acc = (
                    float(accuracy)
                    if isinstance(accuracy, int | float)
                    else first_number(ctx.row.get(str(accuracy)))
                    if accuracy
                    else None
                )
                if acc is not None and is_null(acc, cast("list[Any]", spec.get("accuracy_null_values") or [])):
                    acc = None
                ctx.emit(
                    col, "position", "position", lon=lon, lat=lat, accuracy_m=acc, crs=str(spec.get("crs") or self.crs)
                )
                return

    def _tenure(self, ctx: _Ctx, columns: dict[str, Any]) -> None:
        """A link row: the title is its type (through the crosswalk) and its number."""
        kind_col = next(c for c, line in columns.items() for s in _lines(line) if s.get("crosswalk") == "tenure_type")
        number_col = next(
            c for c, line in columns.items() for s in _lines(line) if c != kind_col and s.get("key") == "part"
        )
        text, number = as_text(ctx.row.get(kind_col)), as_text(ctx.row.get(number_col))
        if text is None or number is None:
            return
        m = self.vocabs.crosswalk(self.xw("tenure_type")).lookup(text, self.vocabs)
        if m is None:
            self.tracker.note_drift(self.xw("tenure_type"), text)
            return
        code = m.code or text
        ctx.emit(
            number_col,
            "site_tenure",
            "ref",
            of_term=code,
            ref_kind="tenure",
            ref_key=f"{code.lower()}-{number}",
            text=f"{text} {number}",
        )

    # -- one column ---------------------------------------------------------------------------------------------

    def _column(self, ctx: _Ctx, col: str, spec: Spec, cov: TableCoverage) -> None:
        if cov.columns.get(col) in ("excluded", "part_of", "key", "deferred") or "exclude" in spec or "part_of" in spec:
            return
        value = ctx.row.get(col)
        if is_null(value, [*self.null_values, *cast("list[Any]", spec.get("null_values") or [])]):
            return
        if spec.get("case") == "upper" and isinstance(value, str):
            value = value.upper()  # a publisher that writes its codes in mixed case ("Sn" for the crosswalk's SN)
        if "text" in spec:
            self._text(ctx, col, cast("Spec", spec["text"]), value)
        elif "relate" in spec:
            self._relate(ctx, col, cast("Spec", spec["relate"]), value)
        elif "map" in spec:
            self._map(ctx, col, spec, value)

    def _text(self, ctx: _Ctx, col: str, text: Spec, value: object) -> None:
        t = as_text(value)
        if t is None:
            return
        attribute = str(text.get("attribute") or ("work_extent" if text.get("kind") == "WORK_EXTENT" else "text"))
        ctx.emit(col, attribute, "text", of_term=f"text_kind:{text['kind']}" if text.get("kind") else None, text=t)
        for facet in cast("list[Spec]", text.get("facets") or []):
            if facet.get("mode") == "rule" and facet.get("rule") == "dimensions_v1":
                limits = cast("dict[str, float]", facet.get("max_valid") or {})
                factors = cast("dict[str, float]", facet.get("qualifiers") or {})
                for attr in cast("list[str]", facet["attributes"]):
                    dim = dimension(t, attr.removesuffix("_m"), limits.get(attr))
                    if dim is None:
                        continue
                    ctx.emit(
                        col,
                        attr,
                        "number",
                        origin="derived",
                        rule="dimensions_v1",
                        rule_version=DIMENSIONS_V1,
                        confidence=float(factors.get(dim.qualifier or "", 1.0)),
                        basis=f"rule dimensions_v1 on {col}",
                        num=dim.metres,
                        num_min=dim.value_min,
                        num_max=dim.value_max,
                        unit="m",
                        qualifier=dim.qualifier,
                    )

    def _map(self, ctx: _Ctx, col: str, spec: Spec, value: object) -> None:
        target = spec["map"]
        rule = spec.get("rule")
        if rule in DEFERRED_COLUMN_RULES or as_text(value) is None:
            return
        if isinstance(target, dict):  # a routed VALUE: the attribute follows another column
            routes = cast("Spec", target)
            via = ctx.row.get(str(routes["route_by"]))
            attribute = str(
                cast("dict[str, str]", routes["routes"]).get(as_text(via) or "", routes.get("default", "observation"))
            )
            note = "; ".join(
                f"{label}: {t}"
                for c, label in (("Ore Rock Name", "rock"), ("QUALIFIER", "qualifier"))
                if (t := as_text(ctx.row.get(c)))
            )
            ctx.emit(
                col, attribute, "text", note=note or None, text=as_text(value), of_term=f"observation:{as_text(via)}"
            )
            return
        if isinstance(target, list):
            self._rule_multi(ctx, col, cast("list[str]", target), spec, value)
            return
        attribute = str(target)
        if attribute == "position":
            return  # read as a whole, with its other columns, by `_position`
        split = cast("str | None", spec.get("split"))
        if attribute == "working_presence":
            self._presence(ctx, col, spec, value)
        elif "period" in spec and attribute == "record_updated":
            ctx.emit(col, attribute, "period", start=as_day(value), end=as_day(value), precision="day")
        elif "period" in spec:
            p = cast("Spec", spec["period"])
            if "from" in p:  # a year interval over two columns
                start, end = as_year(ctx.row.get(str(p["from"]))), as_year(ctx.row.get(str(p["to"])))
                if start or end:
                    ctx.emit(col, "activity_period", "period", start=start, end=end, precision="year")
            elif "from_label" in p:  # a geological age: labels and millions of years
                label = " to ".join(
                    x
                    for x in (as_text(ctx.row.get(str(p["from_label"]))), as_text(ctx.row.get(str(p["to_label"]))))
                    if x
                )
                ctx.emit(
                    col,
                    attribute,
                    "period",
                    text=label or None,
                    precision="age",
                    start=as_text(ctx.row.get(str(p["from_ma"]))),
                    end=as_text(ctx.row.get(str(p["to_ma"]))),
                )
            else:  # a date the row states
                day = as_day(value)
                ctx.emit(col, attribute, "period", start=day, end=day, precision=str(p.get("precision") or "day"))
        elif "crosswalk" in spec:
            vocab = {"status": SITE_STATUS}.get(attribute, attribute)
            for part in parts(value, split):
                self.term_statement(
                    ctx,
                    col,
                    attribute,
                    part,
                    local=str(spec["crosswalk"]),
                    vocab=vocab,
                    emit_key=part if split else None,
                )
        elif "term" in spec:
            t = cast("Spec", spec["term"])
            if t.get("by_name"):
                for part in parts(value, split or cast("str | None", t.get("split"))):
                    self.term_statement(
                        ctx,
                        col,
                        attribute,
                        part,
                        vocab=str(t["by_name"]),
                        by_name=True,
                        emit_key=part if split else None,
                    )
            else:
                of = ctx.of_term(t)
                self.term_statement(
                    ctx,
                    col,
                    attribute,
                    value,
                    vocab=attribute,
                    source_coded=True,
                    of_term=of,
                    emit_key=spec.get("emit_key"),
                )
        elif split:
            for part in parts(value, split):
                ctx.emit(col, attribute, "text", emit_key=part, text=part)
        elif ("unit" in spec or "unit_from" in spec) and as_float(value) is not None:  # an amount, or a measured angle
            unit = spec.get("unit") or as_text(ctx.row.get(str(spec.get("unit_from"))))
            of = ctx.of_term(cast("Spec", spec.get("of_term") or {}))
            ctx.emit(
                col,
                attribute,
                "number",
                emit_key=cast("str | None", spec.get("emit_key")),
                of_term=of,
                num=as_float(value),
                unit=unit,
                confidence=float(spec.get("confidence", 1.0)),
            )
        elif isinstance(value, int | float | Decimal) and not isinstance(value, bool):
            ctx.emit(col, attribute, "number", num=float(value))
        else:
            ctx.emit(col, attribute, "text", text=as_text(value))

    def _presence(self, ctx: _Ctx, col: str, spec: Spec, value: object) -> None:
        """`{map: working_presence, crosswalk: working_type}`: each word the publisher wrote names a kind of
        working that is present at the site (the same statement the database's working flags give)."""
        stem = self.xw(str(spec["crosswalk"]))
        for part in parts(value, cast("str | None", spec.get("split"))):
            m, _ = term(self.vocabs, self.tracker, stem, None, part)
            if m is None or m.code is None:
                continue
            ctx.emit(
                col,
                "working_presence",
                "term",
                emit_key=m.code,
                of_term=f"{m.vocabulary}:{m.code}",
                confidence=m.confidence,
                term_vocab="working_presence",
                term_code="PRESENT",
                term_match=m.predicate,
                text=part,
            )

    def _rule_multi(self, ctx: _Ctx, col: str, targets: list[str], spec: Spec, value: object) -> None:
        rule = spec.get("rule")
        text = as_text(value)
        if text is None:
            return
        if rule == "working_flag_v1":
            flag = rules.working_flag(text)
            if flag is None:
                self.tracker.note_unhandled("working_flag_v1", text)
                return
            of_spec = cast("Spec", spec.get("of_term") or {})
            m = self.vocabs.crosswalk(self.xw(str(of_spec["crosswalk"]))).lookup(of_spec["value"], self.vocabs)
            of = f"{m.vocabulary}:{m.code}" if m and m.code else f"working_column:{of_spec['value']}"
            key = str(spec.get("emit_key"))
            ctx.emit(
                col,
                "working_presence",
                "term",
                emit_key=key,
                of_term=of,
                rule=rule,
                rule_version=rules.WORKING_FLAG_V1,
                term_vocab="working_presence",
                term_code=flag.presence,
                term_match="rule",
                text=text,
            )
            if flag.number is not None:
                ctx.emit(
                    col,
                    "working_count",
                    "number",
                    emit_key=key,
                    of_term=of,
                    rule=rule,
                    rule_version=rules.WORKING_FLAG_V1,
                    num=float(flag.number),
                    unit="1",
                )
        elif rule == "host_rock_split_v1":
            hr = rules.host_rock_split(text)
            if hr is None:
                self.tracker.note_unhandled("host_rock_split_v1", text)
                return
            for attr, part in zip(targets, hr, strict=True):
                if part:
                    ctx.emit(
                        col,
                        attr,
                        "text",
                        emit_key=str(spec.get("emit_key")),
                        rule=rule,
                        rule_version=rules.HOST_ROCK_SPLIT_V1,
                        text=part,
                    )
        elif rule == "commodity_list_v1":
            sep = None if spec.get("sep") == "whitespace" else str(spec.get("sep", ";"))
            seen: set[str] = set()
            stem = self.xw(str(spec["crosswalk"]))
            for part in rules.commodity_list(text, sep):
                if part.code in seen:
                    continue
                seen.add(part.code)
                m = self.vocabs.crosswalk(stem).lookup(part.code, self.vocabs)
                if m is None or m.code is None:
                    self.tracker.note_drift(stem, part.code)
                    continue
                ctx.emit(
                    col,
                    "commodity",
                    "term",
                    emit_key=part.code,
                    rule=rule,
                    rule_version=rules.COMMODITY_LIST_V1,
                    confidence=m.confidence,
                    term_vocab=m.vocabulary,
                    term_code=m.code,
                    term_match=m.predicate,
                    text=part.token,
                )
        else:
            self.tracker.note_unhandled(f"format2.rule.{rule}", col)

    def _relate(self, ctx: _Ctx, col: str, rel: Spec, value: object) -> None:
        kind = str(rel["kind"])
        text = as_text(value)
        if text is None:
            return
        relation = str(rel.get("relation", "related"))
        key: str | None
        of: str | None = None
        if kind == "site":  # another record of the same site, by a key both sources state (`relation: same_as`)
            found = _template(str(rel.get("key") or "{value}"), ctx.row, value)
            key = None if found is None else f"{rel.get('namespace') or self.source_id}:{int_text(found)}"
        elif kind == "place":
            key = _template(str(rel["key"]), ctx.row, value)
            of = str(rel.get("place_kind"))
        elif kind == "document" and rel.get("key_rule") == "doc_ref_v1":
            ref = rules.doc_ref(text)
            if ref == "unhandled":
                self.tracker.note_unhandled("doc_ref_v1", text)
                return
            key = None if ref is None else f"{cast('rules.DocRef', ref).system}/{cast('rules.DocRef', ref).key}"
        elif kind == "document":
            key = _template(str(rel["key"]).removeprefix("au-qld/"), ctx.row, value)
            of = str(rel.get("document_type") or "") or None
        elif kind == "tenure":
            m = _TENURE.fullmatch(text.upper())
            if m is None:
                self.tracker.note_unhandled("tenure_ref_v1", text)
                return
            key = f"{m.group(1).lower()}-{m.group(2)}"
            of = m.group(1)
        elif kind == "party":
            key = _name_key(text)
            of = str(rel.get("role") or "") or None
        else:
            self.tracker.note_unhandled("relate.kind", kind)
            return
        if key:
            ctx.emit(col, relation, "ref", of_term=of, ref_kind=kind, ref_key=key, text=text)

    # -- a grouped text table -------------------------------------------------------------------------------------

    def _text_groups(
        self, name: str, spec: Spec, rows: list[Row], keycol: str, namespace: str, cov: TableCoverage
    ) -> None:
        columns = cast("dict[str, Any]", spec["columns"])
        group_col = next(c for c, line in columns.items() for s in _lines(line) if s.get("key") == "group")
        text_col = next(c for c, line in columns.items() for s in _lines(line) if "text" in s)
        attribute = str(cast("Spec", cast("Spec", columns[text_col])["text"]).get("attribute", "text"))
        stem = self.xw(str(cast("Spec", columns[group_col])["crosswalk"]))
        groups: dict[tuple[str, str], list[tuple[int, str | None]]] = {}
        for i, row in enumerate(rows):
            key, kind = int_text(row.get(keycol)), as_text(row.get(group_col))
            if key is None or kind is None:
                continue
            groups.setdefault((key, kind), []).append((i, as_text(row.get(text_col))))
        for (key, kind), chunks in groups.items():
            joined = rules.text_join([c for _, c in chunks])
            if not joined:
                continue
            m = self.vocabs.crosswalk(stem).lookup(kind, self.vocabs)
            if m is None:
                self.tracker.note_drift(stem, kind)
            code = f"text_kind:{m.code}" if m and m.code else None
            self.builder.emit(
                site_namespace=namespace,
                site_key=key,
                table=name,
                row=chunks[0][0],
                column=text_col,
                attribute=attribute,
                value_type="text",
                emit_key=kind,
                of_term=code,
                note=f"publisher kind: {kind}",
                rule="text_join_v1",
                rule_version=rules.TEXT_JOIN_V1,
                confidence=m.confidence if m else 1.0,
                basis=f"column {text_col} grouped by {group_col}",
                text=joined,
            )
        cov.statements = self.builder.per_table[name]


class _Ctx:
    """One row being read: how its statements are stamped."""

    def __init__(self, f: Format2, table: str, index: int, namespace: str, key: str, row: Row, rowspec: Spec) -> None:
        self.f, self.table, self.index, self.namespace, self.key, self.row = f, table, index, namespace, key, row
        self.activity = rowspec.get("activity_type")

    def of_term(self, spec: Spec) -> str | None:
        """`{from: Structural Type}` names the row's own term; `{commodity: AU}` a fixed one."""
        if "from" in spec:
            t = as_text(self.row.get(str(spec["from"])))
            return f"{spec['from']}:{t}" if t else None
        if "commodity" in spec:
            return f"commodity:{spec['commodity']}"
        return None

    def emit(self, column: str, attribute: str, vtype: str, **kw: Any) -> None:
        if self.activity and kw.get("emit_key") is None and attribute not in ("position",):
            kw["emit_key"] = str(self.index)
            kw.setdefault("of_term", f"activity:{self.activity}")
        self.f.builder.emit(
            site_namespace=self.namespace,
            site_key=self.key,
            table=self.table,
            row=self.index,
            column=column,
            attribute=attribute,
            value_type=vtype,
            **kw,
        )


# ---------------------------------------------------------------------------------------------------------------
# one source


def harmonise(
    tables: Mapping[str, pa.Table],
    mapping: Spec,
    *,
    source_id: str,
    retrieved_at: datetime,
    vocabs: Vocabularies,
    crs: str | None = None,
    progress: Callable[[str], None] | None = None,
) -> Result:
    """Every table of the source through its mapping. `tables` maps a mapping table name to the source table.

    A source table the mapping does not name is an error (nothing is read without a meaning); a mapping table the source
    lacks is an error when the mapping says it is `complete` (one product, every table exported), and otherwise the
    table belongs to another source of the same product.
    """
    names = list(cast("dict[str, Any]", mapping.get("tables") or {}))
    unnamed = sorted(set(tables) - set(names))
    if unnamed:
        raise KeyError(f"{source_id}: the mapping names no table {unnamed}")
    missing = sorted(set(names) - set(tables))
    if missing and mapping.get("complete"):
        raise KeyError(f"the export lacks tables the mapping names: {missing}")
    f = Format2(mapping, source_id, retrieved_at, vocabs, crs)
    feature_layers: dict[str, pa.Table] = {}
    for name in names:
        if name not in tables:
            continue
        spec = table_spec(mapping, name)
        if progress:
            progress(name)
        if about_sites(spec):
            f.run_table(name, spec, tables[name])
        else:
            feature_layers[name] = tables[name]
    features = harmonise_features(mapping, source_id, feature_layers, vocabs) if feature_layers else None
    drift = dict(f.tracker.drift)
    if features is not None:
        for where, words in features.drift.items():
            drift.setdefault(where, Counter()).update(words)
        for name, n in sorted(features.rows.items()):
            f.coverage.append(TableCoverage(name, rows=n, columns=dict(features.columns.get(name, {}))))
    return Result(f.builder.table(), f.coverage, drift, f.tracker.unhandled, features)
