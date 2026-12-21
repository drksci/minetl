"""Fetcher tests with in-memory fixtures. No network."""

import io
import zipfile

from ama import fetch


def _zip(csv_text: str, name="d.csv", enc="utf-8-sig") -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, csv_text.encode(enc))
    return b.getvalue()


def test_arcgis_pages_until_transfer_limit_clears(monkeypatch):
    pages = [
        {
            "features": [
                {"attributes": {"id": 1}, "geometry": {"x": 140.0, "y": -20.0}},
                {"attributes": {"id": 2}, "geometry": None},
            ],
            "exceededTransferLimit": True,
        },
        {"features": [{"attributes": {"id": 3}, "geometry": {"x": 141.0, "y": -21.0}}]},
    ]
    urls = []

    def fake(url, tries=6):
        urls.append(url)
        return pages[len(urls) - 1]

    monkeypatch.setattr(fetch, "_get_json", fake)
    out = fetch.fetch_arcgis({"url": "http://x/Layer/12", "native_id": "id", "page_size": 2})
    assert [r["properties"]["id"] for r in out] == [1, 2, 3]
    assert out[0]["geometry"] == [140.0, -20.0] and out[1]["geometry"] is None
    assert "resultOffset=0" in urls[0] and "resultOffset=2" in urls[1]
    assert "outSR=4283" in urls[0] and "orderByFields=id" in urls[0]


def test_csv_zip_strings_nulls_and_bom():
    data = _zip("ID,NAME,X\n1,Alpha,\n2,,5\n")
    out = fetch.parse_csv_zip(data, {"member": "d.csv", "coords": {}})
    assert out[0]["properties"] == {"ID": "1", "NAME": "Alpha", "X": None}
    assert out[1]["properties"]["NAME"] is None and out[1]["properties"]["X"] == "5"
    assert out[0]["geometry"] is None


def test_csv_zip_lon_lat_columns():
    data = _zip("ID,LON,LAT\n1,133.5,-23.5\n2,,\n")
    out = fetch.parse_csv_zip(data, {"member": "d.csv", "coords": {"lon": "LON", "lat": "LAT"}})
    assert out[0]["geometry"] == [133.5, -23.5] and out[1]["geometry"] is None


def test_csv_zip_mga_conversion():
    # MGA zone 53 central meridian is 135E; easting 500000 lies on it.
    data = _zip("ID,E,N,Z\n1,500000,7500000,53\n2,,,\n")
    src = {
        "member": "d.csv",
        "coords": {"easting": "E", "northing": "N", "zone": "Z", "epsg_base": 28300, "to_epsg": 4283},
    }
    out = fetch.parse_csv_zip(data, src)
    lon, lat = out[0]["geometry"]
    assert abs(lon - 135.0) < 1e-6 and -23 < lat < -22
    assert set(out[0]["properties"]) == {"ID", "E", "N", "Z"}  # fetcher adds no fields
    assert out[1]["geometry"] is None
