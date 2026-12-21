"""The related views (SPEC-MODEL 9.3) from a small canonical layer and gold: party names reach the parties view (persons
withheld), and documents, parties and workings_summary rows say which product they came from, so the site page can fill
its Source cell. Offline: a canonical layer and gold written to a temporary folder."""

from __future__ import annotations

import datetime as dt

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ama import store as store_mod
from ama.model import engine, mapping2, views
from ama.model import statements as S

SITE = "AMA-AAAAAAAAAA"
UID = "au_qld_minocc:1"
P = "au_qld_minocc_db"
REC = f"ama://record/au-qld/{P}"


def _write(st, path: str, t: pa.Table) -> None:
    st.write(f"ama://canonical/{path}", S.to_parquet_bytes(t))


@pytest.fixture()
def built(tmp_path):
    gold = tmp_path / "gold"
    (gold / "sites" / "AU").mkdir(parents=True)
    (gold / "features" / "AU").mkdir(parents=True)
    pq.write_table(
        pa.table({"ama_id": [SITE], "country": ["AU"], "admin1": ["AU-QLD"]}), gold / "sites" / "AU" / "AU-QLD.parquet"
    )
    pq.write_table(pa.table({"site_uid": [UID], "ama_id": [SITE]}), gold / "site_members.parquet")
    pq.write_table(
        pa.table(
            {
                "ama_id": [SITE, SITE],
                "feature_uid": ["f1", "f2"],
                "feature_type": ["SHAFT", "SHAFT"],
                "link_rule": ["ref", "nearest"],
                "depth_m": [12.0, None],
                "remediation_status": [None, None],
                "source_id": ["au_qld_am", "au_qld_mineopenings"],
            }
        ),
        gold / "features" / "AU" / "AU-QLD.parquet",
    )
    st = store_mod.local_layer("canonical", tmp_path / "canonical")
    act = f"ama://activity/au-qld/{P}/explorer/a1"
    doc = "ama://doc/au-qld/minocc-br/br1"
    org, person = "ama://party/au-qld/acme-mining-n-l", "ama://party/au-qld/john-smith"
    rel = lambda kind, f, t, role, table: {
        "relation_id": f"{kind}-{f}-{t}",
        "relation": kind,
        "from_id": f,
        "to_id": t,
        "role": role,  # noqa: E731
        "link_rule": "key",
        "provenance": "source",
        "confidence": 1.0,
        "evidence": f"{P}/{table}/1",
        "record_id": f"{REC}/{table}/1",
        "rank": "normal",
    }
    _write(
        st,
        f"relations/{P}.parquet",
        S.table(
            [
                rel("site_activity", UID, act, None, "explorer"),
                rel("activity_party", act, org, "EXPLORER", "explorer"),
                rel("activity_party", act, person, "EXPLORER", "explorer"),
                rel("site_document", UID, doc, "cited_by", "biblio"),
            ],
            S.RELATION,
            S.RELATION_KEY,
        ),
    )
    _write(
        st,
        f"activities/{P}.parquet",
        S.table(
            [
                {
                    "activity_id": act,
                    "product": P,
                    "record_id": f"{REC}/explorer/1",
                    "activity_type": "EXPLORATION",
                    "period_type": "INTERVAL",
                    "t_from": dt.date(1995, 1, 1),
                    "t_to": dt.date(1996, 1, 1),
                }
            ],
            S.entity_schema("activity"),
            ["activity_id"],
        ),
    )
    _write(
        st,
        "parties/au-qld.parquet",
        S.table(
            [
                {"party_id": org, "name": "Acme Mining N.L.", "party_kind": "ORGANISATION", "jurisdiction": "au-qld"},
                {"party_id": person, "name": "John Smith", "party_kind": "PERSON", "jurisdiction": "au-qld"},
            ],
            S.entity_schema("party"),
            ["party_id"],
        ),
    )
    _write(
        st,
        "documents/au-qld.parquet",
        S.table(
            [{"document_id": doc, "system": "minocc-br", "native_ref": "BR 1", "document_type": "SURVEY_PUBLICATION"}],
            S.entity_schema("document"),
            ["document_id"],
        ),
    )
    stm = [
        {
            "statement_id": "s1",
            "subject_id": UID,
            "subject_kind": "site",
            "attribute": "working_presence",
            "of_term": "working_type:SHAFT",
            "rank": "normal",
            "value_type": "term",
            "term_code": "PRESENT",
            "provenance": "source",
            "confidence": 1.0,
            "evidence": f"{P}/workings/1",
            "record_id": f"{REC}/workings/1",
        },
        {
            "statement_id": "s2",
            "subject_id": UID,
            "subject_kind": "site",
            "attribute": "working_count",
            "of_term": "working_type:SHAFT",
            "rank": "normal",
            "value_type": "count",
            "q_value": 2.0,
            "provenance": "source",
            "confidence": 1.0,
            "evidence": f"{P}/workings/1",
            "record_id": f"{REC}/workings/1",
        },
    ]
    _write(st, f"statements/{P}/workings.parquet", S.table(stm, S.STATEMENT, S.STATEMENT_KEY))
    return views.compile_views(st, gold)


def test_parties_carry_the_company_name_and_withhold_persons(built):
    rows = {r["party_id"]: r for r in built["parties"].to_pylist()}
    assert rows["ama://party/au-qld/acme-mining-n-l"]["name"] == "Acme Mining N.L."
    assert rows["ama://party/au-qld/john-smith"]["name"] is None  # M13: a person's name never enters a view


def test_documents_and_parties_say_which_product_they_came_from(built):
    for view, table in (("documents", "biblio"), ("parties", "explorer")):
        for r in built[view].to_pylist():
            assert (r["source_id"], r["record_id"]) == (P, f"{REC}/{table}/1"), view


def test_activities_name_the_product_not_the_jurisdiction(built):
    assert {r["source_id"] for r in built["activities"].to_pylist()} == {P}


def test_workings_summary_counts_nearest_links_and_names_every_source(built):
    (row,) = built["workings_summary"].to_pylist()
    assert (row["stated_presence"], row["stated_count"], row["positioned_count"], row["positioned_count_nearest"]) == (
        "PRESENT",
        2,
        1,
        1,
    )
    assert row["source_ids"] == sorted([P, "au_qld_am", "au_qld_mineopenings"])
    assert (row["min_depth_m"], row["max_depth_m"]) == (12.0, 12.0)


def test_the_engine_names_each_party_by_its_most_frequent_spelling():
    """Part A's gap: the party entity's core `name` was set after its table was built, so every party had a null name."""
    m = mapping2.load(P)
    key = next(k for k in m.tables if k.endswith("Explorer"))
    names = [
        "M.I.M. Exploration Pty Ltd",
        "MIM EXPLORATION PTY LTD",
        "M.I.M. Exploration Pty Ltd",
        "John Smith",
        "Acme N.L.",
        "ACME N.L.",
    ]
    rows = [
        {
            "SITE_NO": 1,
            "NAME": "X",
            "LAT94": -20.0,
            "long94": 145.0,
            "MGA_ZONE": 55,
            "EASTING94": 1,
            "NORTHING94": 1,
            "TENURE": None,
            "Start_Year": 1995,
            "End_Year": 1996,
            "Company Name": n,
            "COMMENTS": None,
            "_row": i,
            "_ord": i,
        }
        for i, n in enumerate(names)
    ]
    mt = engine.map_table(P, key, pa.Table.from_pylist(rows), m)
    got = {r["party_id"].rsplit("/", 1)[1]: (r["name"], r["party_kind"]) for r in mt.entities["party"].to_pylist()}
    assert got == {
        "m-i-m-exploration-pty-ltd": ("M.I.M. Exploration Pty Ltd", "ORGANISATION"),
        "mim-exploration-pty-ltd": ("MIM EXPLORATION PTY LTD", "ORGANISATION"),
        "acme-n-l": ("ACME N.L.", "ORGANISATION"),  # a tie: the first spelling in sort order
        "john-smith": ("John Smith", "PERSON"),
    }
