#!/usr/bin/env python
"""Per-site derived terrain / hydrology / imagery-index prototype (no rasters stored).

Fixture: Burra copper mine area, SA. Everything is read remotely:
  * DEM windows via GDAL /vsicurl HTTP range requests on COGs (bytes: GDAL network stats on stdout)
  * Geofabric streams + GA historical aerial photo centres via ArcGIS FeatureServer queries
  * Sentinel-2 / Landsat scene lists via Element84 earth-search STAC
Pinned inputs are in the constants below. Output: result_<site>.json + hillshade PNGs next to this script.
"""
import json, math, os, sys, time

# GDAL prints per-file HTTP byte counts ("Network statistics") to stdout at interpreter exit.
os.environ.setdefault("CPL_VSIL_NETWORK_STATS_ENABLED", "YES")
os.environ.setdefault("CPL_VSIL_SHOW_NETWORK_STATS", "YES")
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "3")
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
import requests
from PIL import Image
from pyproj import Transformer
from rasterio.windows import from_bounds
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import transform as shp_transform  # noqa: deprecated alias, fine for prototype

OUT = Path(__file__).resolve().parent
SITE = {"site_id": "fixture-burra", "lon": 138.8719, "lat": -33.7025}
HALF_M = 1000.0  # 2 km box
UTM = "EPSG:32754"  # WGS84 / UTM 54S (fixture only; pick zone per site in production)

DEMS = {
    # name: (url, source id/version, kind)
    "cop_glo30": (
        "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_S34_00_E138_00_DEM/"
        "Copernicus_DSM_COG_10_S34_00_E138_00_DEM.tif",
        "cop-dem-glo-30/Copernicus_DSM_COG_10_S34_00_E138_00", "DSM 1 arc-sec"),
    "ga_demh_1s": (
        "https://data.dea.ga.gov.au/projects/elevation/ga_srtm_dem1sv1_0/demh1sv1_0.tif",
        "ga_srtm_dem1sv1_0/007f754d-6b3b-4a34-beaf-557c4eff2daa#dem_h", "bare-earth hydro-enforced 1 arc-sec"),
}
AGOL = "https://services-ap1.arcgis.com/ypkPEy1AmwPKGNNv/arcgis/rest/services"
GEOFABRIC_MAPPED = AGOL + "/Geofabric_Surface_Hydrology_Cartography/FeatureServer/9"   # AHGF Mapped Stream - All (V3x)
GEOFABRIC_NETWORK = AGOL + "/Geofabric_Surface_Hydrology_Network/FeatureServer/7"      # AHGF Network Stream - All (V3x)
HAP_CENTRES = AGOL + "/HAP_DAA_DIST_Mar26_gdb/FeatureServer/0"                         # GA HAP photo centres (Mar 2026)
E84 = "https://earth-search.aws.element84.com/v1"
STAC_WINDOW = "1980-01-01T00:00:00Z/2026-12-01T00:00:00Z"  # fixed for determinism

S = requests.Session()
S.headers["User-Agent"] = "terrain-prototype/0.1"
NET = Counter()


def box(lon, lat, half_m):
    dlat = half_m / 110574.0
    dlon = half_m / (111320.0 * math.cos(math.radians(lat)))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def terrain(name, url, source, kind):
    t0 = time.perf_counter()
    w, s, e, n = box(SITE["lon"], SITE["lat"], HALF_M)
    with rasterio.open("/vsicurl/" + url) as ds:
        win = from_bounds(w, s, e, n, ds.transform).round_offsets().round_lengths()
        win = rasterio.windows.Window(win.col_off - 1, win.row_off - 1, win.width + 2, win.height + 2)  # 1 px pad
        z = ds.read(1, window=win, masked=True).astype("float64")
        resx, resy = ds.res
        tr = ds.window_transform(win)
        crs = str(ds.crs)
    z = z.filled(np.nan)
    dx = resx * 111320.0 * math.cos(math.radians(SITE["lat"]))  # metres per pixel E-W
    dy = resy * 110574.0                                         # metres per pixel N-S
    dzdy, dzdx = np.gradient(z, dy, dx)       # rows increase southwards
    dzdy = -dzdy                              # make +y north
    slope = np.degrees(np.arctan(np.hypot(dzdx, dzdy)))
    aspect = (np.degrees(np.arctan2(-dzdx, -dzdy)) + 360.0) % 360.0  # downslope azimuth, 0=N clockwise
    core = (slice(1, -1), slice(1, -1))
    zc, sc, ac = z[core], slope[core], aspect[core]
    names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    m = sc > 1.0
    hist = np.bincount((((ac[m] + 22.5) % 360) // 45).astype(int), minlength=8)
    # hillshade (az 315, alt 45)
    az, alt = math.radians(315.0), math.radians(45.0)
    sl, asp = np.arctan(np.hypot(dzdx, dzdy)), np.arctan2(-dzdx, -dzdy)
    hs = np.sin(alt) * np.cos(sl) + np.cos(alt) * np.sin(sl) * np.cos(az - asp)
    img = Image.fromarray(np.clip(hs[core] * 255, 0, 255).astype("uint8"))
    png = OUT / ("hillshade_%s_%s.png" % (SITE["site_id"], name))
    img.resize((img.width * 6, img.height * 6), Image.BILINEAR).save(png)
    return {
        "dem": name, "source": source, "kind": kind, "crs": crs,
        "window_px": [int(zc.shape[0]), int(zc.shape[1])], "pixel_m": [round(dx, 2), round(dy, 2)],
        "nodata_px": int(np.isnan(zc).sum()),
        "elev_min_m": round(float(np.nanmin(zc)), 2), "elev_max_m": round(float(np.nanmax(zc)), 2),
        "elev_mean_m": round(float(np.nanmean(zc)), 2),
        "relief_m": round(float(np.nanmax(zc) - np.nanmin(zc)), 2),
        "slope_mean_deg": round(float(np.nanmean(sc)), 2), "slope_max_deg": round(float(np.nanmax(sc)), 2),
        "aspect_dominant": names[int(hist.argmax())],
        "aspect_hist_N_NE_E_SE_S_SW_W_NW": [int(v) for v in hist],
        "method": "np.gradient on geographic grid, metres via cos(lat) scaling; aspect mode of 8 bins where slope>1deg",
        "hillshade_png": str(png),
        "seconds": round(time.perf_counter() - t0, 2),
    }


def get_json(url, params):
    r = S.get(url, params=params, timeout=90); r.raise_for_status()
    NET["requests"] += 1; NET["bytes"] += len(r.content)
    d = r.json()
    if "error" in d:
        raise RuntimeError(d["error"])
    return d


def near_query(layer, dist_m, out_fields):
    return get_json(layer + "/query", {
        "geometry": "%f,%f" % (SITE["lon"], SITE["lat"]), "geometryType": "esriGeometryPoint", "inSR": 4326,
        "spatialRel": "esriSpatialRelIntersects", "distance": dist_m, "units": "esriSRUnit_Meter",
        "outFields": out_fields, "returnGeometry": "true", "outSR": 4326, "orderByFields": "OBJECTID", "f": "json"})


def hydrology():
    t0 = time.perf_counter(); b0 = NET["bytes"]
    to_m = Transformer.from_crs("EPSG:4326", UTM, always_xy=True).transform
    p = shp_transform(to_m, Point(SITE["lon"], SITE["lat"]))
    out = {"source": "BoM Geofabric (AHGF) V3x via Digital Atlas of Australia ArcGIS FeatureServer",
           "search_radius_m": 10000, "distance_crs": UTM}
    for key, layer in (("mapped_stream", GEOFABRIC_MAPPED), ("network_stream", GEOFABRIC_NETWORK)):
        d = near_query(layer, 10000, "*")
        rows = []
        for f in d["features"]:
            g = shp_transform(to_m, MultiLineString([LineString(path) for path in f["geometry"]["paths"]]))
            rows.append((round(g.distance(p), 1), f["attributes"]))
        rows.sort(key=lambda r: (r[0], r[1]["HydroID"]))
        named = [r for r in rows if (r[1]["Name"] or "").strip()]
        fmt = lambda r: None if r is None else {"distance_m": r[0], "hydro_id": r[1]["HydroID"],
                                                "name": (r[1]["Name"] or "").strip() or None,
                                                "hierarchy": r[1]["Hierarchy"], "perennial": r[1]["Perennial"],
                                                "upstream_stream_len_m": r[1].get("UpstrGeoLn"),
                                                "upstream_area_m2": r[1].get("UpstrDArea")}
        out[key] = {"layer": layer, "n_within_radius": len(rows), "truncated": bool(d.get("exceededTransferLimit")),
                    "nearest": fmt(rows[0] if rows else None), "nearest_named": fmt(named[0] if named else None)}
    out["seconds"] = round(time.perf_counter() - t0, 2); out["bytes"] = NET["bytes"] - b0
    return out


def stac_all(collection, query=None):
    body = {"collections": [collection], "intersects": {"type": "Point", "coordinates": [SITE["lon"], SITE["lat"]]},
            "datetime": STAC_WINDOW, "limit": 250,
            "fields": {"include": ["id", "properties.datetime", "properties.platform", "properties.eo:cloud_cover"],
                       "exclude": ["assets", "links", "geometry", "bbox"]}}
    if query:
        body["query"] = query
    url, items = E84 + "/search", []
    while True:
        r = S.post(url, json=body, timeout=90); r.raise_for_status()
        NET["requests"] += 1; NET["bytes"] += len(r.content)
        d = r.json(); items += d["features"]
        nxt = [l for l in d.get("links", []) if l["rel"] == "next"]
        if not nxt or not d["features"]:
            break
        url, body = nxt[0]["href"], nxt[0].get("body", body)
    dts = sorted(f["properties"]["datetime"] for f in items)
    return {"collection": collection, "api": E84, "query": query, "n_items": len(items),
            "n_unique_dates": len({d[:10] for d in dts}),
            "first": dts[0][:10] if dts else None, "last": dts[-1][:10] if dts else None,
            "by_platform": dict(sorted(Counter(f["properties"].get("platform") for f in items).items()))}


def imagery_index():
    t0 = time.perf_counter(); b0 = NET["bytes"]
    out = {"stac_window": STAC_WINDOW,
           "sentinel2_l2a_cloud_lt20": stac_all("sentinel-2-l2a", {"eo:cloud_cover": {"lt": 20}}),
           "landsat_c2_l2_all": stac_all("landsat-c2-l2")}
    # GA Historical Aerial Photography photo centres: a frame "covers" the site if the site is within
    # half a 9-inch (0.2286 m) frame side at the film's average scale of the photo centre (approximation).
    to_m = Transformer.from_crs("EPSG:4326", UTM, always_xy=True).transform
    p = shp_transform(to_m, Point(SITE["lon"], SITE["lat"]))
    d = near_query(HAP_CENTRES, 12000, "FILM_NUMBER,RUN,FRAME,DATE_START,YEAR_START,AVE_SCALE,FILM_TYPE,SCANNED")
    films = {}
    for f in d["features"]:
        a = f["attributes"]
        dist = shp_transform(to_m, Point(f["geometry"]["x"], f["geometry"]["y"])).distance(p)
        if a["AVE_SCALE"] and dist <= 0.1143 * a["AVE_SCALE"]:
            k = a["FILM_NUMBER"]
            date = (datetime.fromtimestamp(a["DATE_START"] / 1000, timezone.utc).date().isoformat()
                    if a["DATE_START"] is not None else None)
            e = films.setdefault(k, {"film": k, "year": a["YEAR_START"], "date_start": date, "scale": a["AVE_SCALE"],
                                     "film_type": a["FILM_TYPE"], "scanned": a["SCANNED"], "n_frames": 0,
                                     "nearest_centre_m": None})
            e["n_frames"] += 1
            e["nearest_centre_m"] = round(dist if e["nearest_centre_m"] is None else min(dist, e["nearest_centre_m"]), 0)
    out["ga_hap_photo_centres"] = {"layer": HAP_CENTRES, "candidates_within_12km": len(d["features"]),
                                   "method": "centre within 0.1143 m x AVE_SCALE of site",
                                   "films_covering": sorted(films.values(), key=lambda e: (str(e["year"]), e["film"]))}
    out["seconds"] = round(time.perf_counter() - t0, 2); out["bytes"] = NET["bytes"] - b0
    return out


def main():
    t0 = time.perf_counter()
    res = {"site": SITE, "box_half_m": HALF_M, "bbox_wgs84": [round(v, 5) for v in box(SITE["lon"], SITE["lat"], HALF_M)],
           "versions": {"rasterio": rasterio.__version__, "gdal": rasterio.__gdal_version__, "numpy": np.__version__}}
    res["terrain"] = [terrain(k, *v) for k, v in DEMS.items()]
    res["hydrology"] = hydrology()
    res["imagery_index"] = imagery_index()
    res["total_seconds"] = round(time.perf_counter() - t0, 2)
    res["json_api_bytes"] = NET["bytes"]; res["json_api_requests"] = NET["requests"]
    out = OUT / ("result_%s.json" % SITE["site_id"])
    out.write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", out, "total_seconds", res["total_seconds"], file=sys.stderr)


if __name__ == "__main__":
    main()
