"""Column profiles: shapes, fill, distinct, ranges, lengths; no free text or names dumped."""

from __future__ import annotations

import pyarrow as pa

from ama.stage import profile


def prof(name, values, typ=None):
    t = pa.table({name: pa.array(values, type=typ)})
    return profile.profile_table(t)["columns"][0]


def test_shapes_digits_to_9_letters_to_A_punctuation_kept():
    assert profile.shape("99 LONG, 9 WIDE") == "99 AAAA, 9 AAAA"
    assert profile.shape("AB 1234") == "AA 9999"
    assert profile.shape(">99") == ">99"
    assert profile.shape("x" * 100).endswith("…") and len(profile.shape("x" * 100)) == profile.SHAPE_WIDTH + 1


def test_numeric_column_fill_distinct_min_max():
    c = prof("depth", [1, 5, 5, None, 20], pa.int64())
    assert (c["rows"], c["fill"], c["distinct"], c["min"], c["max"]) == (5, 4, 3, 1, 20)
    assert c["shapes"][0] == {"shape": "9", "count": 3}  # 1, 5 and 5; 20 is "99"
    assert "length" not in c


def test_text_column_lengths_and_top_shapes():
    vals = ["12 LONG, 3 WIDE"] * 3 + ["4 LONG, 2 WIDE", "", None, "unknown"]
    c = prof("size", vals)
    assert c["fill"] == 6 and c["empty"] == 1 and c["distinct"] == 4
    assert c["length"]["min"] == 0 and c["length"]["max"] == 15
    assert c["shapes"][0] == {"shape": "99 AAAA, 9 AAAA", "count": 3}
    assert c["shape_count"] == 4


def test_top_values_only_for_code_like_columns():
    codes = prof("STATUS", ["OPEN"] * 5 + ["CLOSED"] * 3)
    assert codes["top_values"] == [{"value": "OPEN", "count": 5}, {"value": "CLOSED", "count": 3}]
    unique_names = prof("SITE", [f"mine {i}" for i in range(50)])  # every value once: not a code
    assert "top_values" not in unique_names
    named = prof("OPERATOR_NAME", ["BHP", "BHP", "RIO", "RIO"])  # looks like names by column name
    assert "top_values" not in named
    wide = prof("CODE", [f"c{i % 300}" for i in range(900)])  # more than 200 distinct values
    assert wide["distinct"] == 300 and "top_values" not in wide
    long_text = prof("DESC", ["x" * 100, "x" * 100, "y" * 100, "y" * 100])
    assert "top_values" not in long_text


def test_all_null_column_and_internal_columns_are_not_profiled():
    t = pa.table(
        {
            "a": pa.array([None, None], type=pa.string()),
            "_row": ["1", "2"],
            "_geometry": pa.array([None, None], type=pa.binary()),
        }
    )
    p = profile.profile_table(t)
    assert (
        [c["name"] for c in p["columns"]] == ["a"] and p["columns"][0]["fill"] == 0 and p["columns"][0]["distinct"] == 0
    )


def test_summary_has_counts_only():
    p = profile.profile_table(pa.table({"a": ["secret", "secret", "x"]}))
    s = profile.summary(p)
    assert s == [{"name": "a", "type": "string", "fill": 3, "distinct": 2}]
