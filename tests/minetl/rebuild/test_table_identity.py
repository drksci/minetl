"""What a source's published tables say about themselves: the CRS of the geometry, the column that names a row, a hash
of each row and the publisher's own words for the columns; and that a table which says the same is not sent again."""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
from fakes import LAYER_URL, FakeArcgis
from test_minetl_wfs import URL, FakeWfs

import minetl
from minetl.connectors import registry
from minetl.connectors.ports import require_shapes_in
from minetl.contracts import row_hash, table_path
from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.metadata import (
    META_CONTENT,
    META_CRS,
    META_GEO,
    META_INPUT,
    META_KEY,
    META_KEY_FROM,
    META_TABLE,
    META_TABLES,
)
from minetl.contracts.records import About
from minetl.contracts.states import KeyFrom
from minetl.core.arrow import is_added, parquet_bytes, with_added
from minetl.core.errors import ChangedShapeError
from minetl.engine import stamp
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.producers.decode import MIN_KEY_ROWS, decode_tables, identified
from minetl.runner import compact
from minetl.store.files import FsFiles
from rebuild import test_cycle, test_publish
from rebuild.serving import (
    API_ROOT,
    STAC_ROOT,
    FakeApi,
    Images,
    Releases,
    Served,
    adapter,
    connector,
    resuming,
    source_spec,
)
from rebuild.serving import CASES as SERVED
from rebuild.test_cycle import AT, GOOD, WEEK

WKID = {"wkid": 4283, "latestWkid": 4283}


class Layer(FakeArcgis):
    """The recorded layer, whose pages state their CRS and whose description says something of two columns."""

    def __init__(self, reference: Mapping[str, Any] | None = WKID) -> None:
        super().__init__()
        self.reference = reference
        self.layer["editingInfo"] = {"lastEditDate": 1_750_000_000_000}
        for f in self.layer["fields"]:
            if f["name"] == "occur_name":
                f["alias"] = f["name"]
            if f["name"] == "loc_accuracy":
                f["alias"] = "How well placed"
                f["domain"] = {"type": "codedValue", "codedValues": [{"name": "Large", "code": "L"}]}

    def _reply(self, payload: object, headers: dict[str, str] | None = None) -> Any:
        if self.reference and isinstance(payload, dict) and "features" in payload:
            payload = {"spatialReference": self.reference, **cast("dict[str, Any]", payload)}
        return super()._reply(cast("object", payload), headers)

    def edited(self) -> None:
        self.etag = f'"{len(self.calls)}"'
        self.layer["editingInfo"] = {"lastEditDate": self.layer["editingInfo"]["lastEditDate"] + 1}


def _world(tmp: Path) -> tuple[test_cycle.World, Layer]:
    world = test_cycle.World(tmp)
    layer = Layer()
    world.publishers.layer = layer
    return world, layer


DATA = table_path(GOOD, "data", 0)


def _published(world: test_cycle.World) -> pa.Table:
    with world.source_repo.open(DATA) as f:
        return pq.read_table(io.BytesIO(f.read()))


def _said(table: pa.Table) -> dict[str, str]:
    return {k.decode(): v.decode() for k, v in (table.schema.metadata or {}).items()}


def _words(table: pa.Table, column: str) -> dict[str, str]:
    """What the publisher says of a column."""
    return {k.decode(): v.decode() for k, v in (table.schema.field(column).metadata or {}).items()}


def _sql(query: str) -> list[Any]:
    return cast("Any", duckdb).sql(query).fetchall()


def _landed(tmp: Path, spec: Any, fake: object) -> dict[str, pa.Table]:
    """The source landed and decoded, as a run does it."""
    raw = StoreRaw(FsFiles(f"file://{tmp / 'store'}"), tmp / "scratch")

    async def go() -> dict[str, pa.Table]:
        one = adapter(spec, fake)
        snapshot = await land(one, raw, resuming(raw))
        bodies = [(u, await raw.open(spec.source_id, u)) for u in snapshot.stored]
        tables = one.parse(bodies)
        return identified(decode_tables(tables), one.about(tables, bodies))

    return asyncio.run(go())


def _identified(table: pa.Table, **about: Any) -> pa.Table:
    (out,) = identified(decode_tables({"data": table}), {"data": About(**about)}).values()
    return out


# -- what a published table says -----------------------------------------------------------------------------------


def test_a_published_table_says_its_crs_its_key_and_the_publishers_words(tmp_path: Path) -> None:
    world, _ = _world(tmp_path)
    assert world.run() == 0
    table = _published(world)
    said = _said(table)
    assert (said[META_CRS], said[META_KEY], said[META_KEY_FROM]) == ("EPSG:4283", "objectid", KeyFrom.STATED)
    geo = json.loads(said[META_GEO])
    assert geo["version"] == "1.1.0" and geo["primary_column"] == "geometry_wkb"
    column = geo["columns"]["geometry_wkb"]
    assert column["encoding"] == "WKB" and column["crs"]["id"] == {"authority": "EPSG", "code": 4283}
    words = _words(table, "loc_accuracy")
    assert words["alias"] == "How well placed" and json.loads(words["codes"]) == [{"name": "Large", "code": "L"}]
    assert "alias" not in _words(table, "occur_name"), "it is the name"
    assert table.column_names[-1] == SOURCE_ROW_HASH
    cells = [{k: v for k, v in r.items() if v is not None} for r in table.drop_columns([SOURCE_ROW_HASH]).to_pylist()]
    assert table[SOURCE_ROW_HASH].to_pylist() == [row_hash(c) for c in cells]


def test_duckdb_reads_the_geometry_with_its_crs(tmp_path: Path) -> None:
    world, _ = _world(tmp_path)
    world.run()
    path = tmp_path / "t.parquet"
    path.write_bytes(world.source_repo.read(DATA))
    kind = _sql(f"SELECT typeof(geometry_wkb) FROM '{path}' LIMIT 1")[0][0]
    assert kind.startswith("GEOMETRY") and "4283" in kind


def test_a_layer_in_another_crs_keeps_the_last_table(tmp_path: Path) -> None:
    world, layer = _world(tmp_path)
    world.run()
    before = world.source_repo.tree()[DATA]
    layer.reference = {"wkid": 102100, "latestWkid": 3857}
    layer.features.pop()
    layer.edited()
    world.run(AT + WEEK)
    assert world.source_repo.tree()[DATA] == before
    state = world.states(GOOD, at=AT + WEEK)[GOOD]
    assert state.state == "failing" and state.reason.startswith("changed_shape")


def test_the_card_says_the_key_the_crs_and_the_labels_and_shows_our_columns_apart(tmp_path: Path) -> None:
    world, _ = _world(tmp_path)
    world.run()
    card = world.source_repo.read(f"cards/sources/{GOOD}.md").decode()
    assert "Key: `objectid`, stated by the publisher's service." in card and "CRS: `EPSG:4283`." in card
    assert re.search(r"\| `loc_accuracy` \| \w+ \| How well placed \|", card)
    theirs, ours = card.split("Added by minetl:")
    assert SOURCE_ROW_HASH in ours and "geometry_wkb" in ours
    assert SOURCE_ROW_HASH not in theirs and "| `geometry_wkb`" not in theirs


def _own_feature_id() -> Layer:
    layer = Layer()
    layer.layer["fields"].append({"name": "feature_id", "type": "esriFieldTypeInteger", "alias": "feature_id"})
    for n, f in enumerate(layer.features):
        f["attributes"]["feature_id"] = n
    return layer


def test_the_card_does_not_call_a_publishers_feature_id_ours(tmp_path: Path) -> None:
    world, _ = _world(tmp_path)
    world.publishers.layer = _own_feature_id()
    world.run()
    theirs, ours = world.source_repo.read(f"cards/sources/{GOOD}.md").decode().split("Added by minetl:")
    assert "| `feature_id`" in theirs and "| `feature_id`" not in ours


ADDED = {"feature_id", "folder", "geometry_wkb", "geometry_error", "decode_error", "file_error"}
RASTERS = ("cog_grid_files", "arcgis_image_windows")


@pytest.mark.parametrize("kind", [k for k, c in SERVED.items() if not registry.is_collection(c.spec.kind)])
def test_a_reader_marks_the_columns_it_adds_and_the_frozen_pipeline_does_not_see_it(tmp_path: Path, kind: str) -> None:
    case = SERVED[kind]
    raw = StoreRaw(FsFiles(f"file://{tmp_path / 'store'}"), tmp_path / "scratch")

    async def go() -> Mapping[str, pa.Table]:
        one = adapter(case.spec, case.serve())
        snapshot = await land(one, raw, resuming(raw))
        return one.parse([(u, await raw.open(case.spec.source_id, u)) for u in snapshot.stored])

    for table in asyncio.run(go()).values():
        marked = {f.name for f in table.schema if is_added(f)}
        assert ADDED & set(table.column_names) <= marked
        assert marked <= ADDED | {"url", "cell_size", "max_px"}
    frozen = connector(case.spec, case.serve())
    for table in frozen.decode(list(frozen.pages())).values():
        assert not any(is_added(f) for f in table.schema)


@pytest.mark.parametrize("kind", RASTERS)
def test_a_raster_table_says_no_crs_since_each_row_has_its_own(tmp_path: Path, kind: str) -> None:
    case = SERVED[kind]
    one = adapter(case.spec, case.serve(), tmp_path)
    shape = pa.table({"crs": ["EPSG:3857"], "geometry_wkb": [shapely.to_wkb(shapely.Point(1, 2))]})
    assert one.about({"raster": shape}, ())["raster"].crs is None


# -- once, and not again -------------------------------------------------------------------------------------------


def test_a_new_fetch_of_the_same_rows_is_not_sent_and_a_new_label_is_sent_once(tmp_path: Path) -> None:
    world, layer = _world(tmp_path)
    world.run()
    before = world.source_repo.tree()[DATA]

    layer.edited()
    layer.reference = {"latestWkid": 4283, "wkid": 4283, "vcsWkid": 5111}  # other bytes, and the same table
    pages = len(layer.page_calls)
    assert world.run(AT + WEEK) == 0 and len(layer.page_calls) > pages, "it was fetched"
    assert world.source_repo.tree()[DATA] == before

    layer.edited()
    for f in layer.layer["fields"]:
        if f["name"] == "loc_accuracy":
            f["alias"] = "Accuracy"
    assert world.run(AT + 2 * WEEK) == 0
    after = world.source_repo.tree()[DATA]
    assert after != before and _words(_published(world), "loc_accuracy")["alias"] == "Accuracy"

    layer.edited()
    assert world.run(AT + 3 * WEEK) == 0 and world.source_repo.tree()[DATA] == after


@pytest.mark.parametrize(
    ("key", "value", "is_sent"), [(META_KEY, "x", True), (META_CRS, "x", True), (META_GEO, "{}", False)]
)
def test_a_table_is_sent_for_what_it_says_and_not_for_the_words_of_proj(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str, value: str, is_sent: bool
) -> None:
    for module in (test_publish.sizes, test_publish.raw_module):
        monkeypatch.setattr(module, "TARGET_UNIT_BYTES", test_publish.SMALL, raising=False)
    world = test_publish.World(tmp_path)
    world.fetch(test_publish.OPEN, b"small")
    world.publish()
    path = world.root / world.table(test_publish.OPEN, 2)
    table = pq.read_table(path)
    pq.write_table(table.replace_schema_metadata(_said(table) | {key: value}), path)
    assert (world.publish().uploaded > 0) is is_sent
    assert world.publish().commits == 0


def test_the_parts_of_a_table_change_form_in_one_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A reader between the two forms sees one or the other, whatever the limit of files to a commit."""
    monkeypatch.setattr(test_publish.pub, "MAX_FILES", 1)
    world = test_publish.World(tmp_path)
    world.fetch(test_publish.OPEN, b"small")
    paths = [world.table(test_publish.OPEN, 3, part=n) for n in range(3)]
    world.publish()
    sent = len(world.hub.sent)
    for path in paths:
        old = pq.read_table(world.root / path)
        new, content = stamp.hashed(old)
        meta = _said(old) | {META_CONTENT: content, META_KEY_FROM: str(KeyFrom.NONE)}
        pq.write_table(new.replace_schema_metadata(meta), world.root / path)
    world.publish()
    assert [set(b) for b in world.hub.sent[sent:] if set(b) & set(paths)] == [set(paths)]


def test_merged_parts_keep_what_the_table_says() -> None:
    table = _identified(
        pa.table({"id": [1, 2], "geometry_wkb": [shapely.to_wkb(shapely.Point(1, 2))] * 2}),
        geometry="geometry_wkb",
        crs="EPSG:4283",
        key_column="id",
        fields={"id": {"alias": "Number"}},
    )
    one = parquet_bytes(table, _said(table) | {META_CONTENT: "x", META_INPUT: "y"})
    read = pq.read_table(io.BytesIO(cast("Any", compact)._merge([one, one])))
    assert _said(read)[META_CRS] == "EPSG:4283" and _words(read, "id") == {"alias": "Number"}


# -- the hash of a row ---------------------------------------------------------------------------------------------


def test_a_row_keeps_its_hash_when_a_column_empty_for_it_comes(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = pa.table({"b": ["x", None, "z"], "a": [1, 2, None]})
    table, content = stamp.hashed(rows)
    wider, other = stamp.hashed(rows.append_column("geometry_error", pa.array([None, "bad", None], pa.string())))
    was, now = table[SOURCE_ROW_HASH].to_pylist(), wider[SOURCE_ROW_HASH].to_pylist()
    assert (was[0], was[2]) == (now[0], now[2]) and was[1] != now[1] and content != other
    assert was == [row_hash({"b": "x", "a": 1}), row_hash({"a": 2}), row_hash({"b": "z"})]
    monkeypatch.setattr(stamp, "SLICE_ROWS", 2)
    sliced, same = stamp.hashed(rows)
    assert sliced[SOURCE_ROW_HASH].to_pylist() == was and same == content


def test_a_publishers_column_of_our_name_is_refused() -> None:
    with pytest.raises(ChangedShapeError, match=SOURCE_ROW_HASH):
        stamp.hashed(pa.table({SOURCE_ROW_HASH: ["x"]}))


_LARGE = """
import resource, sys
import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq
from minetl.engine.stamp import hashed
n, part = 14_000_000, 1_000_000
with pq.ParquetWriter(sys.argv[1], pa.schema({"id": pa.int64(), "name": pa.string(), "lat": pa.float64()})) as out:
    for start in range(0, n, part):
        ids = pa.array(range(start, start + part), pa.int64())
        names = pc.binary_join_element_wise("place ", ids.cast(pa.string()), "")
        lat = pc.divide(ids.cast(pa.float64()), 1e6)
        out.write_table(pa.table({"id": ids, "name": names, "lat": lat}))
unit = 1 if sys.platform == "darwin" else 1024
peak = lambda: resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit
table = pq.read_table(sys.argv[1])
before = peak()
from minetl.producers.decode import _is_distinct
assert _is_distinct(table["name"])
out, content = hashed(table)
assert out.num_rows == n and len(content) == 64
print(before, peak())
"""


@pytest.mark.slow
def test_a_table_of_14_million_rows_is_hashed_in_under_3_gb(tmp_path: Path) -> None:
    path = str(tmp_path / "large.parquet")
    env = os.environ | {"PYTHONPATH": str(Path(minetl.__file__).parents[1])}  # this checkout, not the one installed
    done = subprocess.run([sys.executable, "-c", _LARGE, path], capture_output=True, text=True, check=True, env=env)
    before, peak = (int(v) for v in done.stdout.split())
    print(f"table read {before / 1e9:.2f} GB, peak {peak / 1e9:.2f} GB")
    assert peak < 3e9


# -- the key -------------------------------------------------------------------------------------------------------

N = MIN_KEY_ROWS


@pytest.mark.parametrize(
    ("values", "is_found"),
    [
        (list(range(N)), True),
        ([f"MR{n}" for n in range(N)], True),
        ([str(n) for n in range(N)], True),
        ([f"4.2.{n}" for n in range(N)], True),
        ([*range(N - 1), 0], False),  # one repeats
        ([*range(N - 1), None], False),  # one is empty
        ([n / 2 for n in range(N)], False),
        ([f"{n}.5" for n in range(N)], False),  # a measure, as text
        ([f"2026-01-{n + 1:02d}" for n in range(N)], False),
        ([f"Mine {n}" for n in range(N)], False),  # a name
        (["x" * 64 + str(n) for n in range(N)], False),
        (list(range(N - 1)), False),  # too few rows
    ],
)
def test_a_key_is_found_only_in_what_can_be_an_id(values: list[Any], is_found: bool) -> None:
    said = _said(_identified(pa.table({"A": ["same"] * len(values), "B": values})))
    assert (said[META_KEY_FROM], said.get(META_KEY)) == ((KeyFrom.FOUND, "B") if is_found else (KeyFrom.NONE, None))


def test_a_key_that_repeats_is_none_and_a_column_of_ours_is_never_found() -> None:
    few = pa.table({"id": [1, 1]})
    assert _said(_identified(few, key_column="id"))[META_KEY_FROM] == KeyFrom.NONE
    assert _said(_identified(pa.table({"id": [1, 2]}), key_column="id"))[META_KEY_FROM] == KeyFrom.STATED
    theirs = pa.table({"feature_id": [f"f{n}" for n in range(N)]})
    assert _said(_identified(theirs))[META_KEY] == "feature_id", "a publisher's column, whatever its name"
    assert _said(_identified(with_added(theirs, "feature_id")))[META_KEY_FROM] == KeyFrom.NONE
    assert _said(_identified(pa.table({"B": list(range(N))}), may_have_key=False))[META_KEY_FROM] == KeyFrom.NONE


_WFS = source_spec("wfs", URL, "EPSG:4326", type_name="mines:all", min_page_size=1)


def _wfs(fake: FakeWfs, tmp: Path) -> dict[str, str]:
    return _said(_landed(tmp, _WFS, fake)["data"])


def test_a_feature_id_that_geoserver_made_up_is_no_key(tmp_path: Path) -> None:
    stated, made_up = FakeWfs(3), FakeWfs(3)
    for n, f in enumerate(made_up.features):
        f["id"] = f"all.fid--{n}a5c1b2_19a3f_-7e{n}"
    assert _wfs(stated, tmp_path / "a")[META_KEY_FROM] == KeyFrom.STATED
    assert _wfs(made_up, tmp_path / "b")[META_KEY_FROM] == KeyFrom.NONE


# -- the CRS -------------------------------------------------------------------------------------------------------


def test_a_wfs_in_another_crs_is_refused(tmp_path: Path) -> None:
    fake = FakeWfs(3)
    crs = {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::3857"}}
    fake.body_override = json.dumps(
        {"type": "FeatureCollection", "crs": crs, "features": fake.features, "numberMatched": 3}
    ).encode()
    with pytest.raises(ChangedShapeError, match="not the entry's EPSG:4326"):
        _wfs(fake, tmp_path)


def test_a_wfs_that_states_no_crs_is_wgs84_whatever_the_entry_says(tmp_path: Path) -> None:
    silent = FakeWfs(3)
    silent.states_crs = False
    assert _wfs(silent, tmp_path / "a")[META_CRS] == "EPSG:4326"
    projected = source_spec("wfs", URL, "EPSG:25833", type_name="mines:all", min_page_size=1)
    with pytest.raises(ChangedShapeError, match="not the entry's EPSG:25833"):
        _landed(tmp_path / "b", projected, silent)


def test_a_wfs_page_without_geometry_that_states_no_crs_does_not_speak_for_the_rest(tmp_path: Path) -> None:
    class Partly(FakeWfs):
        def get(self, *args: Any, **kw: Any) -> Any:
            self.states_crs = len(self.requests) > 2
            return super().get(*args, **kw)

    spec = source_spec("wfs", URL, "EPSG:4283", type_name="mines:all", page_size=2, min_page_size=1, sort_by="no")
    fake = Partly(7)
    assert _said(_landed(tmp_path, spec, fake)["data"])[META_CRS] == "EPSG:4283"


def test_a_layer_that_states_no_crs_and_cannot_be_in_the_entrys_is_refused(tmp_path: Path) -> None:
    """The check on the coordinates, where no answer states anything: degrees under an entry in metres."""
    projected = source_spec("arcgis", LAYER_URL, "EPSG:28355", page_size=2, min_page_size=1)
    with pytest.raises(ChangedShapeError, match="no coordinate that can be in EPSG:28355"):
        _landed(tmp_path, projected, Layer(reference=None))


@pytest.mark.parametrize(
    ("points", "crs", "is_refused"),
    [
        ([(147, -19)], "EPSG:28355", True),
        ([(147, -19), (500_000, 7_900_000)], "EPSG:28355", False),  # one can be
        ([(500_000, 7_900_000)], "EPSG:4283", True),
        ([(500_000, 7_900_000), (147, -19)], "EPSG:4283", False),
        ([(185, -19)], "EPSG:4326", False),  # east of the date line, counted on
        ([(0, 0), None], "EPSG:28355", False),  # nothing is told
        ([(0, 0), (147, -19)], "EPSG:28355", True),
        ([], "EPSG:28355", False),
    ],
)
def test_shapes_that_cannot_be_in_a_crs_are_refused(points: list[Any], crs: str, is_refused: bool) -> None:
    shapes = pa.chunked_array([[p and shapely.to_wkb(shapely.Point(p)) for p in points]], pa.binary())
    if not is_refused:
        return require_shapes_in(shapes, crs, "it")
    with pytest.raises(ChangedShapeError, match=crs):
        require_shapes_in(shapes, crs, "it")


@pytest.mark.parametrize(
    ("spec", "fake", "crs", "key"),
    [
        (source_spec("ogc_api", API_ROOT, collections=["points"]), FakeApi, "EPSG:4326", KeyFrom.STATED),
        (
            source_spec("stac", STAC_ROOT, "EPSG:4326", children=["latest", "places", "place"]),
            Releases,
            "EPSG:4326",
            KeyFrom.STATED,
        ),
        (source_spec("arcgis_image", "https://x.test/Elevation/ImageServer"), Images, None, None),
    ],
)
def test_each_kind_says_the_crs_it_knows(
    tmp_path: Path, spec: Any, fake: Any, crs: str | None, key: str | None
) -> None:
    (table,) = _landed(tmp_path, spec, fake()).values()
    said = _said(table)
    assert said.get(META_CRS) == crs and META_GEO in said
    if crs is None:
        assert json.loads(said[META_GEO])["columns"]["geometry_wkb"]["crs"] is None, "null: it is not known"
    if key:
        assert said[META_KEY_FROM] == key


def test_a_table_without_geometry_says_nothing_of_a_crs() -> None:
    said = _said(_identified(pa.table({"id": [1]})))
    assert META_CRS not in said and META_GEO not in said
    assert said[META_TABLE] == "data" and said[META_TABLES] == "data"


# -- the shapes ----------------------------------------------------------------------------------------------------


def test_a_shape_with_a_height_is_written_as_iso_and_the_rest_keep_their_bytes() -> None:
    flat, high = shapely.Point(1, 2), shapely.LineString([(1, 2, 3), (4, 5, 6)])
    given = [shapely.to_wkb(flat), shapely.to_wkb(high), None]
    table = _identified(pa.table({"geometry_wkb": pa.array(given, pa.binary())}), geometry="geometry_wkb")
    got = table["geometry_wkb"].to_pylist()
    assert got[0] == given[0] and got[2] is None
    assert got[1] == shapely.to_wkb(high, flavor="iso") != given[1]
    assert shapely.get_coordinates(shapely.from_wkb(got[1]), include_z=True).tolist() == [[1, 2, 3], [4, 5, 6]]


def test_the_rows_of_a_file_keep_the_order_served(tmp_path: Path) -> None:
    ids = [7, 3, 9, 1, 5]
    body = "ID,Name\n" + "".join(f"{n},x\n" for n in ids)
    case = SERVED["file"]
    (table,) = _landed(tmp_path, case.spec, Served(body.encode())).values()
    path = tmp_path / "t.parquet"
    path.write_bytes(parquet_bytes(stamp.hashed(table)[0], {}))
    found = _sql(f"SELECT ID FROM read_parquet('{path}', file_row_number=true) ORDER BY file_row_number")
    assert [int(n) for (n,) in found] == ids
