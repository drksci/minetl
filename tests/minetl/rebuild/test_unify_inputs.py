"""What Unify asks of the source layer that a table does not say of itself (`unify-inputs`): a file and where it is
offered, the order of key spaces, and the order of the rows of an Access table."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# pyright: reportUnknownLambdaType=false, reportUnknownParameterType=false, reportMissingParameterType=false
# (shapely, pyarrow and pyogrio ship partial types)
import io
import json
import shutil
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
import yaml
from test_access_connector import CSV, SCHEMA
from test_minetl_documents import Web, package

from minetl.connectors import fgdc, mdbtools, registry
from minetl.connectors.arcgis_image import SERVICE
from minetl.connectors.drive import Body
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.contracts import facet_path, sha256_hex
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.core.errors import ChangedShapeError
from minetl.landing.connector import ConnectorAdapter, adapter_of
from minetl.landing.ports import UnitRecord
from minetl.landing.raw import StoreRaw
from minetl.producers.blob import blob_rows
from minetl.producers.decode import decode_tables, identified
from minetl.runner.catalogue import Catalogue
from rebuild import test_adapter_ogr
from rebuild.serving import docx, source_spec
from rebuild.test_cycle import FILES, GOOD, LISTING, Publishers, World, catalogue

CATALOG = Path(__file__).resolve().parents[3] / "catalog"


# -- blob and blob_origin --------------------------------------------------------------------------------------------


def _portal() -> Web:
    """Two reports whose Word files are the same bytes, and a third with a file that the collection does not take."""
    packages = [package(f"cr{n}", f"Report {n}") for n in (1, 2)] + [package("cr3", "Report 3")]
    routes: dict[str, Any] = {}
    for p in packages[:2]:
        for r in p["resources"]:
            r["format"] = "docx"
            routes[r["download_url"]] = docx("the same words")
    return Web(packages, routes)


def _rows(world: World, facet: str, partition: str = "all") -> list[dict[str, Any]]:
    return pq.read_table(world.root / facet_path(facet, partition, 0)).to_pylist()


def test_a_file_under_two_listings_is_one_blob_and_two_origins_and_an_unfetched_one_has_no_hash(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(_portal()))
    assert world.run() == 0, world.lines

    (blob,) = _rows(world, "blob")
    assert (blob["byte_count"], blob["storage"]) == (len(docx("the same words")), "keep")
    assert blob["media_type"].endswith("wordprocessingml.document")
    assert blob["id"] == blob["sha256"]

    origins = _rows(world, "blob_origin", LISTING)
    assert {o["source"] for o in origins} == {LISTING}
    assert len({o["id"] for o in origins}) == len(origins) == 6, "each address a publisher lists is one row"
    fetched = [o for o in origins if o["sha256"]]
    assert {o["sha256"] for o in fetched} == {blob["sha256"]} and len(fetched) == 2, "an alternate is not fetched"
    unfetched = [o for o in origins if not o["sha256"]]
    assert len(unfetched) == 4 and sum("cr3" in o["url"] for o in unfetched) == 2
    assert all(o["marker"] for o in origins), "the marker the listing gave"
    published = world.facets_repo.tree()
    assert facet_path("blob", "all", 0) in published and facet_path("blob_origin", LISTING, 0) in published


def test_a_second_run_makes_no_blob_again_and_uploads_nothing(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(_portal()))
    assert world.run() == 0, world.lines
    heads = world.source_repo.head(), world.facets_repo.head()
    path = world.root / facet_path("blob_origin", LISTING, 0)
    written = path.stat().st_mtime_ns
    world.lines.clear()
    assert world.run() == 0, world.lines
    assert (world.source_repo.head(), world.facets_repo.head()) == heads and path.stat().st_mtime_ns == written
    assert not [line for line in world.lines if line.startswith("blob") and " calls=0 " not in line], world.lines


@pytest.mark.fast
def test_a_listing_of_links_is_of_files_offered() -> None:
    table = pa.table({"url": ["https://x.test/a.kmz", "https://x.test/a.kmz", None], "name": ["a", "b", "c"]})
    spec = ConnectorSpec(source_id="xx_test_source", kind="kml_links", url="https://x.test/d.kml")
    kind = registry.build(spec, ConnectorContext(http=None, staging=None))  # pyright: ignore[reportArgumentType]
    assert "data" in type(kind).lists_files  # pyright: ignore[reportAttributeAccessIssue]
    offered = type(kind).offered(table)  # pyright: ignore[reportAttributeAccessIssue]
    assert offered.to_pylist()[0] == {"url": "https://x.test/a.kmz", "marker": None}


# -- what a publisher says of a column -------------------------------------------------------------------------------

FGDC = b"""<metadata><eainfo><detailed><enttyp><enttypl>mines</enttypl></enttyp>
<attr><attrlabl>code</attrlabl><attalias>Mine code</attalias><attrdef>The code of the mine.</attrdef>
<attrdomv><edom><edomv>007</edomv><edomvd>Bond</edomvd></edom></attrdomv></attr>
<attr><attrlabl>not_a_column</attrlabl><attrdef>Nothing.</attrdef></attr>
</detailed></eainfo></metadata>"""
SAID = {
    b"alias": b"Mine code",
    b"description": b"The code of the mine.",
    b"codes": b'[{"code": "007", "name": "Bond"}]',
}


def _zipped(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, body in members.items():
            z.writestr(name, body)
    return out.getvalue()


def _shapefile(extra: dict[str, bytes]) -> bytes:
    with zipfile.ZipFile(io.BytesIO(test_adapter_ogr.archive("shapefile"))) as z:
        return _zipped({n: z.read(n) for n in z.namelist()} | extra)


def _file(body: bytes, **options: Any) -> tuple[ConnectorAdapter, list[tuple[UnitRecord, bytes]]]:
    spec = source_spec("file", "https://x.test/a.zip", "EPSG:4326", archive="zip", **options)
    unit = UnitRecord(
        "xx_test_source/data/page:data-000000", sha256_hex(body), len(body), "landed", "data", "data",
        "application/zip", "zip",
    )  # fmt: skip
    return adapter_of(spec, cast("Any", None), cast("Any", None)), [(unit, body)]


def _read_back(tmp_path: Path, body: bytes, **options: Any) -> pa.Table:
    """The one table of a document as `decode` writes it, read from the file."""
    adapter, bodies = _file(body, **options)
    tables = adapter.parse(bodies)
    (table,) = identified(decode_tables(tables), adapter.about(tables, bodies)).values()
    pq.write_table(table, tmp_path / "t.parquet")
    return pq.read_table(tmp_path / "t.parquet")


@pytest.mark.parametrize(
    "body,options",
    [
        (_shapefile({"data/mines.shp.xml": FGDC}), {"format": "shapefile"}),
        (_zipped({"mines.csv": b"code,area\n007,1\n", "about.xml": FGDC}), {"format": "csv", "member": "mines.csv"}),
    ],
    ids=["shapefile", "csv"],
)
def test_a_column_described_beside_a_file_carries_it(tmp_path: Path, body: bytes, options: dict[str, Any]) -> None:
    table = _read_back(tmp_path, body, **options)
    assert SAID.items() <= (table.schema.field("code").metadata or {}).items()
    assert b"description" not in (table.schema.field("area").metadata or {})


def test_the_alias_a_geodatabase_holds_for_a_column_goes_with_it(tmp_path: Path) -> None:
    from pyogrio.raw import write_arrow

    path = tmp_path / "gdb" / "mines.gdb"
    path.parent.mkdir()
    field = pa.field("code", pa.string(), metadata={"GDAL:OGR:alternative_name": "Mine code"})
    point = bytes(shapely.to_wkb(shapely.Point(1, 2)))
    table = pa.table([pa.array(["007"]), pa.array([point])], schema=pa.schema([field, pa.field("wkb", pa.binary())]))
    write_arrow(table, str(path), driver="OpenFileGDB", geometry_name="wkb", geometry_type="Point", crs="EPSG:4326")
    body = _zipped({str(f.relative_to(path.parent)): f.read_bytes() for f in path.rglob("*") if f.is_file()})
    read = _read_back(tmp_path, body, format="gdb")
    assert (read.schema.field("code").metadata or {})[b"alias"] == b"Mine code"


def test_a_source_that_says_nothing_of_its_columns_has_none(tmp_path: Path) -> None:
    plain = _shapefile({})
    table = _read_back(tmp_path, plain, format="shapefile")
    assert not any({b"alias", b"description", b"codes"} & set(f.metadata or {}) for f in table.schema)


@pytest.mark.fast
def test_an_image_service_says_what_its_fields_are() -> None:
    spec = source_spec("arcgis_image", "https://x.test/rest/services/a/ImageServer")
    kind = registry.build(spec, ConnectorContext(http=None, staging=None))  # pyright: ignore[reportArgumentType]
    description = {"fields": [{"name": "Year", "alias": "Year taken"}]}
    body = Body(SERVICE, json.dumps(description).encode(), "aux")
    assert kind.described("data", [body]) == {"Year": {"alias": "Year taken"}}  # pyright: ignore[reportAttributeAccessIssue]


def test_a_table_is_matched_to_its_entity_however_the_publisher_punctuates_it() -> None:
    columns = {"code": {"alias": "Code"}}
    found = [("DIG 2025-0009 tblOccurrence", {}), ("DIG 2025-0009 tblSummary", columns)]
    assert fgdc.of_table(found, "DIG_2025-0009_tblSummary", ["DIG_2025-0009_tblOccurrence"]) == columns
    assert fgdc.of_table(found, "DIG_2025-0009_tblOther", ["DIG_2025-0009_tblSummary"]) == {}


_A, _B = {"a": {"alias": "A"}}, {"b": {"alias": "B"}}


@pytest.mark.fast
@pytest.mark.parametrize(
    "found,table,others,said",
    [
        ([("mines", _A), ("abandoned_mines", _B)], "abandoned_mines", ["mines"], _B),
        ([("mines", _A), ("old_mines", _B)], "au_old_mines", [], _B),
        ([("mines", _A)], "abandoned_mines", ["mines"], {}),
        ([("roads", _A)], "mines", ["roads"], {}),
        ([("Topographic mine symbols", _A)], "usmin_points", ["usmin_polygons"], _A),
    ],
    ids=["exact-first", "longest-end", "end-of-another", "lone-of-another", "lone-of-none"],
)
def test_words_do_not_land_on_another_table(
    found: list[tuple[str, fgdc.Columns]], table: str, others: list[str], said: fgdc.Columns
) -> None:
    assert fgdc.of_table(found, table, others) == said


@pytest.mark.parametrize("encoding", ["Shift_JIS", "no-such-encoding"])
def test_a_record_in_an_encoding_that_cannot_be_read_is_logged_and_the_table_is_decoded(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, encoding: str
) -> None:
    record = f'<?xml version="1.0" encoding="{encoding}"?>'.encode() + FGDC
    for body, options in (
        (_shapefile({"data/mines.shp.xml": record}), {"format": "shapefile"}),
        (_zipped({"mines.csv": b"code,area\n007,1\n", "about.xml": record}), {"format": "csv", "member": "mines.csv"}),
    ):
        caplog.clear()
        table = _read_back(tmp_path, body, **options)
        assert table.num_rows and b"description" not in (table.schema.field("code").metadata or {})
        assert "cannot be read" in caplog.text


@pytest.mark.fast
def test_a_blob_carries_every_licence_its_sources_state() -> None:
    def unit(sha: str) -> UnitRecord:
        return UnitRecord(f"xx/data/{sha}", sha, 1, "landed", "data", "data", "application/pdf", "pdf")

    rows = blob_rows(
        [
            (unit("a"), "keep", "CC-BY-4.0"),
            (unit("a"), "keep", "CC0-1.0"),
            (unit("a"), "keep", NOT_STATED_LICENCE),
            (unit("b"), "keep", NOT_STATED_LICENCE),
        ]
    )
    assert rows["licence"].to_pylist() == ["CC-BY-4.0 AND CC0-1.0", NOT_STATED_LICENCE]


def test_a_second_run_with_nothing_new_reads_no_body(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://example.org/mines.zip"
    world = World(tmp_path, GOOD, publishers=Publishers(Web([], {url: _shapefile({"data/mines.shp.xml": FGDC})})))
    entry = {
        "title": "Mines",
        "publisher": "A Survey",
        "country": "AU",
        "kind": "file",
        "url": url,
        "crs": "EPSG:4326",
        "options": {"format": "shapefile", "archive": "zip"},
        "licence": "CC-BY-4.0",
    }
    catalogue(world.catalog, GOOD, extra={"au_test_mines": entry})
    read: list[str] = []
    real = StoreRaw.body

    async def counted(self: StoreRaw, source: str, unit: UnitRecord) -> bytes | Path:
        read.append(source)
        return await real(self, source, unit)

    monkeypatch.setattr(StoreRaw, "body", counted)
    assert world.run() == 0, world.lines
    assert "au_test_mines" in read
    (table,) = (world.root / "tables" / "au_test_mines").rglob("*.parquet")
    assert SAID.items() <= (pq.read_schema(table).field("code").metadata or {}).items()
    read.clear()
    assert world.run() == 0, world.lines
    assert read == []


# -- key spaces ------------------------------------------------------------------------------------------------------


def _catalog(tmp: Path) -> Path:
    root = tmp / "catalog"
    for name in ("mappings", "sources"):
        shutil.copytree(CATALOG / name, root / name)
    shutil.copy(CATALOG / "key_spaces.yaml", root / "key_spaces.yaml")
    return root


# the first order: the day the own source's entry was first committed, then its id. A new one goes at the end.
PINNED = (
    "au_act_minocc",
    "au_nat_eno",
    "au_nsw_mineview",
    "au_nt_modat",
    "au_qld_minocc",
    "au_sa_mindep",
    "au_tas_minocc",
    "au_vic_mineralp",
    "au_vic_minsite",
    "au_wa_minedex",
    "au_qld_abandonedmines",
    "au_qld_am",
    "au_qld_am_ugw",
    "au_qld_coal",
    "au_qld_mineopenings",
    "au_qld_minocc_db",
    "au_vic_shafts",
    "au_wa_wabmines",
    "au_nat_geofabric_catchments",
    "au_nat_geofabric_streams",
    "au_nsw_minocc",
    "au_qld_am_program",
    "au_qld_am_ugo",
    "au_qld_county_maps",
    "au_qld_drainage_basins",
    "au_qld_drainage_subbasins",
    "au_qld_gauges_closed",
    "au_qld_gauges_open",
    "au_qld_lidar_project_extents",
    "au_qld_mining_blocks_index",
    "au_qld_mining_regions",
    "au_qld_parish_maps",
    "au_qld_sheets_100k",
    "au_qld_sheets_250k",
    "au_qld_stream_order",
    "au_vic_former_mining",
    "cz_cgs_dulni_dila",
    "us_usgs_usmin",
)


@pytest.mark.fast
def test_every_key_space_a_mapping_names_has_one_line_and_one_own_source() -> None:
    spaces = Catalogue(CATALOG).key_spaces
    names = [s.name for s in spaces]
    assert len(set(names)) == len(names)
    assert {s.source for s in spaces} <= set(Catalogue(CATALOG).entries)
    assert {"au_nat_eno", "au_qld_coal", "au_qld_minocc_db", "au_qld_am_program", "cz_cgs_dulni_dila"} <= set(names)


@pytest.mark.fast
def test_no_line_moves_or_goes() -> None:
    names = tuple(s.name for s in Catalogue(CATALOG).key_spaces)
    assert names[: len(PINNED)] == PINNED


@pytest.mark.fast
def test_a_new_key_space_is_refused_by_name_until_it_has_a_line_at_the_end(tmp_path: Path) -> None:
    root = _catalog(tmp_path)
    before = Catalogue(root).key_spaces
    mapping = {"tables": {"data": {"row": {"kind": "site", "namespace": "au_qld_am_new", "key": ["id"]}}}}
    (root / "mappings" / "au_qld_am.yaml").write_text(yaml.safe_dump(mapping))
    with pytest.raises(ChangedShapeError, match="au_qld_am_new"):
        _ = Catalogue(root).key_spaces
    with (root / "key_spaces.yaml").open("a") as f:
        f.write("- {key_space: au_qld_am_new, source: au_qld_am}\n")
    after = Catalogue(root).key_spaces
    assert after[:-1] == before and after[-1].name == "au_qld_am_new"


@pytest.mark.fast
def test_a_second_line_for_a_key_space_and_an_unknown_own_source_are_refused(tmp_path: Path) -> None:
    root = _catalog(tmp_path)
    lines = (root / "key_spaces.yaml").read_text()
    for line, said in (
        ("- {key_space: au_nat_eno, source: au_nat_mineview}\n", "au_nat_eno"),
        ("- {key_space: au_qld_other, source: au_qld_nothing}\n", "au_qld_nothing"),
    ):
        (root / "key_spaces.yaml").write_text(lines + line)
        with pytest.raises(ChangedShapeError, match=said):
            _ = Catalogue(root).key_spaces


# -- the order of an Access table ------------------------------------------------------------------------------------


@pytest.fixture
def unsorted_access(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """`mdb-export` gives the rows of `Location` by no column's order."""
    declared = [c.name for c in mdbtools.parse_schema(SCHEMA)["Location"]]
    records = list(mdbtools._read(io.StringIO(CSV, newline=""), declared))  # pyright: ignore[reportPrivateUsage]
    records.reverse()

    def rows(path: Path, table: str, declared: list[str] | None = None) -> Iterator[Any]:
        yield from records

    monkeypatch.setattr(mdbtools, "rows", rows)
    monkeypatch.setattr(mdbtools, "count", lambda p, t: len(records))
    monkeypatch.setattr(mdbtools, "table_names", lambda p: ["Location"])
    monkeypatch.setattr(mdbtools, "schema_text", lambda p: SCHEMA)
    monkeypatch.setattr(mdbtools, "version", lambda: "mdbtools vTEST")
    yield [values[columns.index("SITE_NO")] or "" for columns, values in records]


def test_the_rows_of_an_access_table_keep_the_order_of_mdb_export(tmp_path: Path, unsorted_access: list[str]) -> None:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("db.mdb", b"x")
    spec = ConnectorSpec(
        source_id="xx_test_source",
        kind="file",
        url="https://x.test/db.zip",
        options={"format": "mdb", "archive": "zip"},
    )
    kind = registry.build(spec, ConnectorContext(http=None, staging=None))  # pyright: ignore[reportArgumentType]
    (table,) = kind.parse([Body("data", archive.getvalue())]).values()  # pyright: ignore[reportAttributeAccessIssue]
    assert [str(v) for v in table["SITE_NO"].to_pylist()] == unsorted_access
    assert unsorted_access != sorted(unsorted_access)
