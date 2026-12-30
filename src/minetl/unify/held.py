"""Whether a column of a kind's table can hold a value, and as what: one test for the choice, which skips a statement
that fails it, for the reasons, which call it `invalid`, for the tables, and for what an expression works out."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from pathlib import Path

from minetl.unify.names import ValueType

ABOUT = "about"  # the qualifier of a value that is not exactly what was said
# a year, a month, a day or a time, in ISO 8601
_DATE = "^[0-9]{4}(-[0-9]{2}(-[0-9]{2}([T ].*)?)?)?$"


def literal(value: str) -> str:
    """A string constant of SQL."""
    return "'" + value.replace("'", "''") + "'"


def files_of(paths: Sequence[Path]) -> str:
    """The rows of those Parquet files, as SQL reads them."""
    return f"read_parquet([{', '.join(literal(str(p)) for p in paths)}])"


def timestamp(date: str) -> str:
    """The SQL expression `date` as a time, where a year or a month stands for its first day; null if it is no date."""
    return (
        f"CASE WHEN regexp_matches({date}, '{_DATE}') THEN TRY_CAST({date} || "
        f"CASE length({date}) WHEN 4 THEN '-01-01' WHEN 7 THEN '-01' ELSE '' END AS TIMESTAMP) END"
    )


def is_whole(number: str) -> str:
    """Whether `number` is one that a count can hold."""
    return f"{number} = trunc({number}) AND abs({number}) < 9e18"


def is_flag(term: str) -> str:
    return f"{term} IN ('true', 'false')"


def _is_period(text: str) -> str:
    """Whether `text` is a date, or a period of ISO 8601-2: two dates, the first of which may be `..`."""
    return (
        f"len(string_split({text}, '/')) <= 2 AND len(list_filter(string_split({text}, '/'), "
        f"lambda d: d <> '..' AND ({timestamp('d')}) IS NULL)) = 0 AND {text} <> '..'"
    )


_PERIOD = """CASE WHEN s.ends IS NULL OR s.ends = s.starts THEN s.starts
    WHEN s.starts IS NULL THEN '../' || s.ends ELSE s.starts || '/' || s.ends END"""


def stated(rule: str, target: str | None = None) -> tuple[str, str, str]:
    """The value of a statement `s` as its property holds it, by the row `rule` of the property's rules: what is text,
    a term or a flag; a number; a geometry. All three are null where the column cannot hold what was said. `target` is
    the row of the record that a reference names."""
    number = f"""CASE WHEN isfinite(s.number) AND ({rule}.unit IS NULL OR s.unit = {rule}.unit) THEN s.number
        WHEN {rule}.is_year AND s.number IS NULL THEN year({timestamp(_end(rule))}) END"""
    thing = f"{target}.thing_id, " if target else ""
    text = f"""CASE {rule}.type
        WHEN '{ValueType.TERM}' THEN coalesce(s.term, s.text)
        WHEN '{ValueType.RELATION}' THEN coalesce({thing}s.ref_id, s.text, s.term)
        WHEN '{ValueType.TIME}' THEN CASE
            WHEN s.starts IS NULL AND s.ends IS NULL THEN CASE WHEN {_is_period("s.text")} THEN s.text END
            WHEN {_is_period(f"({_PERIOD})")} THEN {_PERIOD} END
        WHEN '{ValueType.FLAG}' THEN CASE WHEN {is_flag("s.term")} THEN s.term END
        WHEN '{ValueType.NAME}' THEN coalesce(s.text, s.term)
        WHEN '{ValueType.TEXT}' THEN coalesce(s.text, s.term) END"""
    numbers = f"""CASE {rule}.type
        WHEN '{ValueType.QUANTITY}' THEN {number}
        WHEN '{ValueType.COUNT}' THEN CASE WHEN {is_whole(f"({number})")}
            THEN {number} END END"""
    return text, numbers, f"CASE WHEN {rule}.type = '{ValueType.GEOMETRY}' THEN s.geometry_wkb END"


def _end(rule: str) -> str:
    """The date of a period that stands for a year: its end where the largest is taken, else its start."""
    return f"CASE WHEN {rule}.how = 'largest' THEN coalesce(s.ends, s.starts) ELSE coalesce(s.starts, s.ends) END"


def holds(rule: str) -> str:
    """Whether the column of its property, by the row `rule`, can hold a statement `s`; a property with no row has no
    column to keep it out of."""
    return f"({rule}.type IS NULL OR {' OR '.join(f'({value}) IS NOT NULL' for value in stated(rule))})"


def qualifier(rule: str) -> str:
    """The qualifier of a statement `s`: a year that stands for a period of several is only about right."""
    return (
        f"coalesce(s.qualifier, CASE WHEN {rule}.is_year AND s.number IS NULL AND s.ends IS NOT NULL "
        f"AND substr(s.starts, 1, 4) IS DISTINCT FROM substr(s.ends, 1, 4) THEN '{ABOUT}' END)"
    )


def worked_out(
    held: ValueType, duck: str, is_list: bool, terms: Collection[str], of: Collection[str] | None, raw: str
) -> str:
    """What an expression gave, `raw`, as its column: by the checks of a stated value, null where nothing passes.
    `duck` is the column's type, `terms` those of its list and `of` those that its values may be about."""

    def among(value: str, allowed: Collection[str]) -> str:
        return f"CAST({value} AS VARCHAR) IN ({', '.join(map(literal, allowed))})"

    def passes(x: str) -> str:
        number = f"TRY_CAST({x} AS DOUBLE)"
        match held:
            case ValueType.TERM:
                return among(x, terms)
            case ValueType.COUNT:
                return is_whole(number)
            case ValueType.QUANTITY:
                return f"isfinite({number})"
            case ValueType.FLAG:
                return among(x, ("true", "false"))
            case ValueType.TIME:
                return _is_period(f"CAST({x} AS VARCHAR)")
            case _:
                return f"{x} IS NOT NULL"

    if not is_list:
        return f"CASE WHEN {passes(raw)} THEN CAST({raw} AS {duck}) END"
    one = passes("x")
    if of is not None:
        one = f"""{passes('x."value"')} AND (x."of" IS NULL OR {among('x."of"', of)})"""
    kept = f"CAST(list_filter({raw}, lambda x: {one}) AS {duck})"
    return f"CASE WHEN len({kept}) > 0 THEN {kept} END"
