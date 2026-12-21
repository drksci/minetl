"""Harmonise: a source's `source/` tables, read through its mapping, become statements in our ontology (D149, D163).

Two interpreters, one per mapping format, writing the same statement table (`statements.py`):

* **format 1** (`catalog/mappings/au_qld_minocc.yaml`): one flat table, `fields:` with `from`, `op`, `map`, `sep`.
* **format 2** (`catalog/mappings/au_qld_minocc_db.yaml`): `tables:` with a disposition for every column.

Nothing here reads the network or a clock. A value the mapping cannot place is not guessed: an unmapped publisher word
is counted as drift (`Result.drift`), a value a rule does not handle is counted as unhandled, and a column or table
whose rule is not built yet is listed as deferred with its reason (`Result.coverage`). The same inputs give the same
statements, in the same order.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow ships partial types)
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast

import pyarrow as pa

from minetl.core import rules
from minetl.core.keys import int_text
from minetl.core.measure import DIMENSIONS_V1, dimension
from minetl.sources.crosswalk import Match, Vocabularies
from minetl.sources.statements import StatementBuilder

Row = dict[str, Any]
Spec = dict[str, Any]

# Rules and columns the format-2 interpreter does not execute yet. The table or column is listed as deferred.
DEFERRED_TABLE_RULES = frozenset(
    {"production_date_v1", "ore_amount_v1", "production_items_v1", "resource_ore_v1", "resource_items_v1"}
)
DEFERRED_COLUMN_RULES = frozenset({"size_band_v2", "size_band_v1"})
DISPOSITIONS = ("harmonised", "excluded", "part_of", "key", "deferred", "absent")

SERVICE_TABLE = "data"  # the service's one table (`source/<id>/data.parquet`)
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


# ---------------------------------------------------------------------------------------------------------------
# cell helpers


def clean(value: object) -> object | None:
    """None for a null, an empty string or one space (`null_values: ["", " "]`); strings are trimmed."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    return value


def as_text(value: object) -> str | None:
    v = clean(value)
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, datetime):
        return v.date().isoformat()
    return str(v)


def as_float(value: object) -> float | None:
    v = clean(value)
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float | Decimal):
        return float(v)
    try:
        return float(str(v))
    except ValueError:
        return None


def as_year(value: object) -> str | None:
    n = as_float(value)
    return None if n is None else str(int(n))


def as_day(value: object) -> str | None:
    v = clean(value)
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return None if v is None else str(v)[:10]


def _rows(table: pa.Table) -> list[Row]:
    return table.to_pylist()


class Tracker:
    """Where the interpreters count what they could not place."""

    def __init__(self) -> None:
        self.drift: dict[str, Counter[str]] = {}
        self.unhandled: dict[str, Counter[str]] = {}

    def note_drift(self, where: str, value: object) -> None:
        self.drift.setdefault(where, Counter())[str(value)] += 1

    def note_unhandled(self, rule: str, value: object) -> None:
        self.unhandled.setdefault(rule, Counter())[str(value)[:60]] += 1


def _term(
    vocabs: Vocabularies, tracker: Tracker, stem: str | None, vocab: str | None, value: object
) -> tuple[Match | None, str | None]:
    """The term the publisher's `value` stands for: through a crosswalk when there is one, else by the vocabulary."""
    text = as_text(value)
    if text is None:
        return None, None
    if stem:
        m = vocabs.crosswalk(stem).lookup(text, vocabs)
        if m is None:
            tracker.note_drift(stem, text)
        return m, text
    if vocab:
        code = vocabs.get(vocab).code(text)
        if code is None:
            tracker.note_drift(vocab, text)
            return None, text
        return Match(vocab, code, "exact", 1.0), text
    return None, text


# ---------------------------------------------------------------------------------------------------------------
# format 1: the live service


def harmonise_service(
    table: pa.Table,
    mapping: Spec,
    *,
    source_id: str,
    native_id: str,
    retrieved_at: datetime,
    vocabs: Vocabularies,
) -> Result:
    """One flat table, `fields:` of the format-1 mapping. Every field is read from the row; none is overwritten."""
    mapping_version = int(mapping.get("mapping_version", 1))
    builder = StatementBuilder(source_id, mapping_version, retrieved_at)
    tracker = Tracker()
    fields = cast("dict[str, Spec]", mapping["fields"])
    maps = cast("dict[str, dict[str, str]]", mapping.get("maps") or {})
    crs = str(cast("dict[str, Any]", mapping.get("constants") or {}).get("coord_crs_src", "EPSG:4283"))
    coverage = TableCoverage(SERVICE_TABLE)
    for i, row in enumerate(_rows(table)):
        coverage.rows += 1
        key = int_text(row.get(native_id))
        if key is None:
            continue

        def emit(
            attribute: str, column: str, vtype: str, conf: float, i: int = i, key: str = key, **values: Any
        ) -> None:
            builder.emit(
                site_key=key,
                table=SERVICE_TABLE,
                row=i,
                column=column,
                attribute=attribute,
                value_type=vtype,
                confidence=conf,
                **values,
            )

        for name, spec in fields.items():
            column = str(spec["from"])
            op = spec.get("op")
            conf = float(spec.get("confidence", 1.0))
            raw = clean(row.get(column))
            if raw is None or name in ("lon", "lat", "coord_accuracy_m"):
                continue
            if op is None:
                emit(name, column, "text", conf, text=as_text(raw))
            elif op == "map":
                code = maps.get(str(spec["map"]), {}).get(str(raw))
                vocab = SITE_STATUS if name == "status" else name
                own = vocabs.get(vocab).code(code) if code else None
                if own is None:
                    tracker.note_drift(f"{source_id}.maps.{spec['map']}", raw)
                else:
                    emit(
                        name,
                        column,
                        "term",
                        conf,
                        term_vocab=vocab,
                        term_code=own,
                        term_match="mapped",
                        text=as_text(raw),
                    )
            elif op == "codes":
                sep = str(spec.get("sep", ";"))
                seen: set[str] = set()
                for part in rules.commodity_list(as_text(raw), sep):
                    if part.code in seen:
                        continue
                    seen.add(part.code)
                    m = vocabs.crosswalk("au_qld_minocc.commodity_code").lookup(part.code, vocabs)
                    if m is None or m.code is None:
                        tracker.note_drift("au_qld_minocc.commodity_code", part.code)
                        continue
                    emit(
                        "commodity",
                        column,
                        "term",
                        conf,
                        emit_key=part.code,
                        term_vocab=m.vocabulary,
                        term_code=m.code,
                        term_match=m.predicate,
                        text=part.token,
                    )
            elif op == "upper":
                text = (as_text(raw) or "").upper()
                m = vocabs.crosswalk("au_qld_minocc.commodity_code").lookup(text, vocabs)
                if m is None or m.code is None:
                    tracker.note_drift("au_qld_minocc.commodity_code", text)
                else:
                    emit(
                        "primary_commodity_code",
                        column,
                        "term",
                        conf,
                        term_vocab=m.vocabulary,
                        term_code=m.code,
                        term_match=m.predicate,
                        text=as_text(raw),
                    )
            elif op == "parse":
                dim = dimension(as_text(raw), str(spec["select"]), cast("float | None", spec.get("max_valid")))
                if dim is None:
                    continue
                factor = float(cast("dict[str, float]", spec.get("qualifiers") or {}).get(dim.qualifier or "", 1.0))
                emit(
                    name,
                    column,
                    "number",
                    conf * factor,
                    origin="derived",
                    rule="dimensions_v1",
                    rule_version=DIMENSIONS_V1,
                    basis=f"rule dimensions_v1 on {column}",
                    num=dim.metres,
                    num_min=dim.value_min,
                    num_max=dim.value_max,
                    unit="m",
                    qualifier=dim.qualifier,
                )
            else:
                tracker.note_unhandled(f"format1.op.{op}", name)
        lon, lat = as_float(row.get(str(fields["lon"]["from"]))), as_float(row.get(str(fields["lat"]["from"])))
        if lon is not None and lat is not None:
            accuracy = as_float(row.get(str(fields["coord_accuracy_m"]["from"])))
            emit(
                "position",
                str(fields["lat"]["from"]),
                "position",
                float(fields["lat"].get("confidence", 1.0)),
                lon=lon,
                lat=lat,
                accuracy_m=accuracy,
                crs=crs,
            )
    for spec in fields.values():
        column = str(spec["from"])
        coverage.columns[column] = "harmonised" if column in table.column_names else "absent"
    coverage.statements = len(builder)
    return Result(builder.table(), [coverage], tracker.drift, tracker.unhandled)


# ---------------------------------------------------------------------------------------------------------------
# format 2: the database


def _template(text: str, row: Row, value: object) -> str | None:
    """`field-{FIELD_ID}`, `{REFERENCE lower, no space}`, `cr{CR number int}`, `{value}`; None when a part is empty."""
    missing = False

    def sub(m: re.Match[str]) -> str:
        nonlocal missing
        name, _, mods = m.group(1).partition(" lower, no space")
        name, int_mod = (name[:-4], True) if name.endswith(" int") else (name, False)
        v = value if name == "value" else row.get(name)
        t = as_text(v)
        if t is None:
            missing = True
            return ""
        if int_mod:
            digits = re.sub(r"\D", "", t)
            if not digits:
                missing = True
                return ""
            return str(int(digits))
        if mods is not None and m.group(1).endswith(" lower, no space"):
            return t.lower().replace(" ", "")
        return t

    out = re.sub(r"\{([^}]+)\}", sub, text)
    return None if missing else out


def _name_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


_TENURE = re.compile(r"\s*([A-Z]+)\s*(\d+)\s*")


class Format2:
    """The interpreter of one format-2 mapping over the exported tables."""

    def __init__(self, mapping: Spec, source_id: str, retrieved_at: datetime, vocabs: Vocabularies) -> None:
        self.mapping = mapping
        self.source_id = source_id
        self.vocabs = vocabs
        self.builder = StatementBuilder(source_id, int(mapping.get("mapping_version", 1)), retrieved_at)
        self.tracker = Tracker()
        self.crosswalks = cast("dict[str, str]", mapping.get("crosswalks") or {})
        self.coverage: list[TableCoverage] = []

    # -- helpers ------------------------------------------------------------------------------------------------

    def xw(self, local: str) -> str:
        return self.crosswalks[local]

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
        origin: str = "source",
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
        m, _ = _term(self.vocabs, self.tracker, self.xw(local) if local else None, vocab, text)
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
        columns = cast("dict[str, Any]", spec["columns"])
        deferred = sorted(
            {
                str(s.get("rule"))
                for s in columns.values()
                if isinstance(s, dict) and s.get("rule") in DEFERRED_TABLE_RULES
            }
        )
        if deferred:
            cov.deferred_reason = f"rules not built yet: {', '.join(deferred)}"
            for col in columns:
                cov.columns[col] = "deferred"
            return
        present = set(table.column_names)
        rowspec = cast("Spec", spec["row"])
        sitecol = next(
            (
                c
                for c, s in columns.items()
                if isinstance(s, dict) and cast("Spec", s).get("key") in ("subject", "native_id")
            ),
            "SITE_NO",
        )
        rows = _rows(table)
        grouped = bool(rowspec.get("group_by"))
        for col, line in columns.items():
            cov.columns[col] = self._disposition(line, col in present)
        if grouped:
            self._text_groups(name, spec, rows, sitecol, cov)
        else:
            for i, row in enumerate(rows):
                key = int_text(row.get(sitecol))
                if key is None:
                    continue
                ctx = _Ctx(self, name, i, key, row, rowspec)
                for col, line in columns.items():
                    if col in present and isinstance(line, dict):
                        self._column(ctx, col, cast("Spec", line), cov)
                self._position(ctx, columns)
                entity = cast("Spec", spec.get("entity") or {})
                if entity.get("kind") == "tenure":
                    self._tenure(ctx, columns)
        cov.statements = self.builder.per_table[name]

    @staticmethod
    def _disposition(line: Any, present: bool) -> str:
        if not present:
            return "absent"
        if isinstance(line, list):
            return "harmonised"
        spec = cast("Spec", line)
        if "exclude" in spec:
            return "excluded"
        if "part_of" in spec:
            return "part_of"
        if spec.get("key") in ("subject", "native_id", "group", "part"):
            return "key"
        if spec.get("rule") in DEFERRED_COLUMN_RULES:
            return "deferred"
        return "harmonised"

    def _position(self, ctx: _Ctx, columns: dict[str, Any]) -> None:
        for col, line in columns.items():
            if isinstance(line, dict) and cast("Spec", line).get("map") == "position":
                spec = cast("Spec", line)
                lat, lon = as_float(ctx.row.get(col)), as_float(ctx.row.get(str(spec["lon"])))
                if lat is None or lon is None:
                    return
                ctx.emit(
                    col,
                    "position",
                    "position",
                    lon=lon,
                    lat=lat,
                    accuracy_m=as_float(ctx.row.get(str(spec.get("accuracy_m")))),
                    crs=str(spec.get("crs", "EPSG:4283")),
                )

    def _tenure(self, ctx: _Ctx, columns: dict[str, Any]) -> None:
        """A link row: the title is its type (through the crosswalk) and its number."""
        kind_col = next(
            c for c, s in columns.items() if isinstance(s, dict) and cast("Spec", s).get("crosswalk") == "tenure_type"
        )
        number_col = next(
            c
            for c, s in columns.items()
            if c != kind_col and isinstance(s, dict) and cast("Spec", s).get("key") == "part"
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
        if cov.columns.get(col) in ("excluded", "part_of", "key", "deferred"):
            return
        value = ctx.row.get(col)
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
        if "period" in spec and attribute == "record_updated":
            ctx.emit(col, attribute, "period", start=as_day(value), end=as_day(value), precision="day")
        elif "period" in spec:
            p = cast("Spec", spec["period"])
            if "from" in p:  # a year interval over two columns
                start, end = as_year(ctx.row.get(str(p["from"]))), as_year(ctx.row.get(str(p["to"])))
                if start or end:
                    ctx.emit(col, "activity_period", "period", start=start, end=end, precision="year")
            else:  # a geological age: labels and millions of years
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
        elif "crosswalk" in spec:
            vocab = {"status": SITE_STATUS}.get(attribute, attribute)
            self.term_statement(ctx, col, attribute, value, local=str(spec["crosswalk"]), vocab=vocab)
        elif "term" in spec:
            t = cast("Spec", spec["term"])
            if t.get("by_name"):
                self.term_statement(ctx, col, attribute, value, vocab=str(t["by_name"]), by_name=True)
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
            )
        elif isinstance(value, int | float | Decimal) and not isinstance(value, bool):
            ctx.emit(col, attribute, "number", num=float(value))
        else:
            ctx.emit(col, attribute, "text", text=as_text(value))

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
            for part in rules.commodity_list(text, sep):
                if part.code in seen:
                    continue
                seen.add(part.code)
                m = self.vocabs.crosswalk(self.xw(str(spec["crosswalk"]))).lookup(part.code, self.vocabs)
                if m is None or m.code is None:
                    self.tracker.note_drift(self.xw(str(spec["crosswalk"])), part.code)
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
        if kind == "place":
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

    # -- the grouped Text table -----------------------------------------------------------------------------------

    def _text_groups(self, name: str, spec: Spec, rows: list[Row], sitecol: str, cov: TableCoverage) -> None:
        columns = cast("dict[str, Any]", spec["columns"])
        group_col = next(c for c, s in columns.items() if isinstance(s, dict) and cast("Spec", s).get("key") == "group")
        text_col = next(c for c, s in columns.items() if isinstance(s, dict) and "text" in cast("Spec", s))
        attribute = str(cast("Spec", cast("Spec", columns[text_col])["text"]).get("attribute", "text"))
        stem = self.xw(str(cast("Spec", columns[group_col])["crosswalk"]))
        groups: dict[tuple[str, str], list[tuple[int, str | None]]] = {}
        for i, row in enumerate(rows):
            key, kind = int_text(row.get(sitecol)), as_text(row.get(group_col))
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

    def __init__(self, f: Format2, table: str, index: int, key: str, row: Row, rowspec: Spec) -> None:
        self.f, self.table, self.index, self.key, self.row = f, table, index, key, row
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
            site_key=self.key,
            table=self.table,
            row=self.index,
            column=column,
            attribute=attribute,
            value_type=vtype,
            **kw,
        )


def harmonise_database(
    tables: dict[str, pa.Table],
    mapping: Spec,
    *,
    source_id: str,
    retrieved_at: datetime,
    vocabs: Vocabularies,
    progress: Callable[[str], None] | None = None,
) -> Result:
    """Every table of the mapping that was exported; a table the mapping names and the export lacks is a failure."""
    f = Format2(mapping, source_id, retrieved_at, vocabs)
    specs = cast("dict[str, Spec]", mapping["tables"])
    missing = sorted(set(specs) - set(tables))
    if missing:
        raise KeyError(f"the export lacks tables the mapping names: {missing}")
    for name, spec in specs.items():
        if progress:
            progress(name)
        f.run_table(name, spec, tables[name])
    return Result(f.builder.table(), f.coverage, f.tracker.drift, f.tracker.unhandled)
