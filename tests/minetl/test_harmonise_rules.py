"""The pure rules ported from AMA: keys, dimensions and the small parsing rules."""

from __future__ import annotations

import pytest

from minetl.core import rules
from minetl.core.keys import SITE_ID_RE, int_text, site_id
from minetl.core.measure import dimension, parse_dimensions


def test_int_text_makes_one_key_of_padded_and_plain() -> None:
    assert int_text("036271") == int_text(36271) == int_text(36271.0) == "36271"
    assert int_text(None) is None
    assert int_text("  ") is None
    assert int_text("A-12") == "A-12"


def test_site_id_has_ama_form_and_is_stable() -> None:
    sid = site_id("au_qld_minocc:37000")
    assert SITE_ID_RE.match(sid)
    assert sid == site_id("au_qld_minocc:37000")
    assert sid != site_id("au_qld_minocc_db:37000")


def test_vulcan_keeps_the_id_it_has_in_ama() -> None:
    assert site_id("au_qld_minocc:37000") == "AMA-AV7MT7WMSC"
    assert site_id("au_qld_minocc:36229") == "AMA-CXS2XQ2XDJ"  # Governor Norman


def test_dimensions_read_axes_qualifiers_and_units() -> None:
    got = parse_dimensions("12 LONG, 3 WIDE AND >5 DEEP")
    assert got["length"].metres == 12 and got["length"].qualifier is None
    assert got["width"].metres == 3
    assert got["depth"].metres == 5 and got["depth"].qualifier == "at_least"
    assert dimension("100 FT DEEP", "depth").metres == pytest.approx(30.48)  # type: ignore[union-attr]
    r = dimension("5-8 M DEEP", "depth")
    assert r is not None and (r.metres, r.value_min, r.value_max, r.qualifier) == (8, 5, 8, "range")


def test_dimension_above_max_valid_is_dropped_not_stored() -> None:
    assert dimension("8 KM DEEP", "depth", max_valid=2500) is None
    assert dimension("nothing here", "depth") is None
    assert dimension(None, "depth") is None


def test_working_flag() -> None:
    assert rules.working_flag("Y") == rules.WorkingFlag("PRESENT", None)
    assert rules.working_flag("3") == rules.WorkingFlag("PRESENT", 3)
    assert rules.working_flag("0") == rules.WorkingFlag("ABSENT", 0)
    assert rules.working_flag("maybe") is None
    assert rules.working_flag(None) is None


def test_host_rock_split_needs_exactly_three_parts() -> None:
    assert rules.host_rock_split("Chillagoe Fm; Silurian; limestone") == rules.HostRock(
        "Chillagoe Fm", "Silurian", "limestone"
    )
    assert rules.host_rock_split("; ; ") == rules.HostRock(None, None, None)
    assert rules.host_rock_split("a; b") is None


def test_commodity_list_takes_leading_letters_and_size() -> None:
    parts = rules.commodity_list("Au(vs);Ag(vs);Au(s)", ";")
    assert [(p.code, p.size) for p in parts] == [("AU", "vs"), ("AG", "vs"), ("AU", "s")]
    assert [p.code for p in rules.commodity_list("PB CU AG", None)] == ["PB", "CU", "AG"]
    assert rules.commodity_list("", ";") == []


def test_text_join_collapses_whitespace_in_row_order() -> None:
    assert rules.text_join(["first  part ", None, "second"]) == "first part second"


def test_doc_ref() -> None:
    assert rules.doc_ref("BR 0123") == rules.DocRef("minocc-br", "br123", "BR 123")
    assert rules.doc_ref("ERMS 9") == rules.DocRef("erms", "erms9", "ERMS 9")
    assert rules.doc_ref(" ") is None
    assert rules.doc_ref("CR 4") == "unhandled"
