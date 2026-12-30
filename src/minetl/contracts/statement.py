"""The `statement` table of the unify layer: its columns, and why a value is marked invalid (design section 7).

The engine adds the other columns of every row (`row_hash`, `producer`, …) when it writes the file;
`schemas/statement.json` describes the published row. `as_at` says when the value was read and not what it says, so the
producer declares it `unhashed`."""

from __future__ import annotations

from typing import Final

import pyarrow as pa

from minetl.contracts.states import Named

STATEMENT_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("record_id", pa.string()),
        ("kind", pa.string()),
        ("property", pa.string()),
        ("of", pa.string()),
        ("text", pa.string()),
        ("number", pa.float64()),
        ("unit", pa.string()),
        ("qualifier", pa.string()),
        ("term", pa.string()),
        ("geometry_wkb", pa.binary()),  # longitude and latitude, WGS 84
        ("ref_id", pa.string()),
        ("starts", pa.string()),  # ISO 8601
        ("ends", pa.string()),
        ("said", pa.string()),
        ("origin", pa.string()),
        ("mapping_origin", pa.string()),
        ("confidence", pa.float64()),
        ("mapping_id", pa.string()),
        ("row", pa.string()),
        ("evidence", pa.string()),  # JSON, under the keys of `Evidence`
        ("erratum_id", pa.string()),
        ("accuracy_m", pa.float64()),
        ("is_invalid", pa.bool_()),
        ("source", pa.string()),
        ("licence", pa.string()),
        ("as_at", pa.string()),  # the stored table's `minetl.fetched_at`, ISO 8601 in UTC
    ]
)


class Evidence:
    """The keys of a statement's `evidence`. Constants and no enumeration: they name parts of a JSON value."""

    TABLE: Final = "table"
    KEY: Final = "key"
    COLUMNS: Final = "columns"  # the stored columns that the value was read from
    INVALID: Final = "invalid"  # an `Invalid`
    GAP: Final = "gap"  # a `Gap`: not the publisher's fault, and no mark of invalid
    AS_SERVED: Final = "as_served"  # a number before its unit was converted
    UNIT_AS_SERVED: Final = "unit_as_served"
    APPLIES: Final = "applies"  # false: the vocabulary says that the property does not apply to this record
    POINT_IS: Final = "point_is"
    NOTE: Final = "note"
    ZONE: Final = "zone"
    LABEL: Final = "label"
    READER: Final = "reader"  # of a `derived` value read out of a text: the reader, and the words it read
    QUOTE: Final = "quote"


class Invalid(Named):
    """Why a statement is marked `is_invalid`; the first that holds, in this order, is given."""

    NOT_A_GEOMETRY = "not_a_geometry"
    EMPTY_GEOMETRY = "empty_geometry"
    NO_CRS = "no_crs"
    NOT_FINITE = "not_finite"
    OFF_THE_GLOBE = "off_the_globe"
    OUTSIDE_COUNTRY = "outside_country"
    NEGATIVE_ACCURACY = "negative_accuracy"
    NOT_A_NUMBER = "not_a_number"
    NOT_A_UNIT = "not_a_unit"
    NOT_A_WHOLE_NUMBER = "not_a_whole_number"
    NOT_A_DATE = "not_a_date"
    ENDS_BEFORE_IT_STARTS = "ends_before_it_starts"
    AFTER_THE_FETCH = "after_the_fetch"
    NOT_A_TERM = "not_a_term"
    NOT_A_FLAG = "not_a_flag"
    BELOW_MINIMUM = "below_minimum"
    ABOVE_MAXIMUM = "above_maximum"
    NOT_THE_PATTERN = "not_the_pattern"
    NOT_OF_THE_TYPE = "not_of_the_type"  # nothing else is wrong, and the property's column cannot hold it


class Gap(Named):
    """Why a number is in no column of its property's unit: what the mapping or the layer lacks, to be counted."""

    NO_UNIT = "no_unit"  # the mapping gives none
    UNIT_NOT_CONVERTED = "unit_not_converted"
