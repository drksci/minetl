"""Experimental. tenement_history: current mineral tenements (Economy/MineralTenement layer 0) at each exemplar point and
within 1.5 km; statewide totals; plus a layer-45 spatial-query workaround test. Cached, one request at a time."""
import sys, os, json, yaml
sys.path.insert(0, os.path.dirname(__file__))
import polite; polite.GAP = 1.5
from polite import getj, STATS
QS = "https://spatial-gis.information.qld.gov.au/arcgis/rest/services"
T = QS + "/Economy/MineralTenement/MapServer/0/query"
ex = yaml.safe_load(open("docs/research/qld-exemplars.yaml"))
out = {}
s, d = getj(T, dict(f="json", where="1=1", returnCountOnly="true")); out["statewide_current"] = d
s, d = getj(T, dict(f="json", where="1=1", outStatistics=json.dumps([{"statisticType": "count", "onStatisticField": "objectid", "outStatisticFieldName": "n"}]), groupByFieldsForStatistics="tenstatus")); out["by_status"] = [f["attributes"] for f in d["features"]] if d and "features" in d else d
s, d = getj(T, dict(f="json", where="1=1", outStatistics=json.dumps([{"statisticType": "count", "onStatisticField": "objectid", "outStatisticFieldName": "n"}]), groupByFieldsForStatistics="tentype")); out["by_type"] = [f["attributes"] for f in d["features"]] if d and "features" in d else d
out["sites"] = {}
for site in ex["sites"]:
    g = dict(geometry=f'{site["lon"]},{site["lat"]}', geometryType="esriGeometryPoint", inSR=4326, spatialRel="esriSpatialRelIntersects")
    s, d1 = getj(T, dict(f="json", returnCountOnly="true", **g))
    s, d2 = getj(T, dict(f="json", returnCountOnly="true", distance=1500, units="esriSRUnit_Meter", **g))
    s, d3 = getj(T, dict(f="json", outFields="tenname,tentype,tenstatus,tenowner,grantdate,expiredate", returnGeometry="false", **g))
    out["sites"][site["ama_id"]] = dict(at_point=d1 and d1.get("count"), within_1500m=d2 and d2.get("count"),
        rows=[f["attributes"] for f in (d3 or {}).get("features", [])][:5])
    json.dump(out, open(sys.argv[1], "w"))
    print(site["ama_id"], out["sites"][site["ama_id"]]["at_point"], out["sites"][site["ama_id"]]["within_1500m"], flush=True)
# layer 45 workarounds
A = QS + "/GeoscientificInformation/AbandonedMines/MapServer/45/query"
v = ex["sites"][0]
tests = {
 "envelope_4326": dict(geometry=f'{v["lon"]-0.014},{v["lat"]-0.014},{v["lon"]+0.014},{v["lat"]+0.014}', geometryType="esriGeometryEnvelope", inSR=4326),
 "point_3857_via_where": dict(where="minocc_id = 37000"),
}
out["layer45"] = {}
for k, p in tests.items():
    s, d = getj(A, dict(f="json", returnCountOnly="true", spatialRel="esriSpatialRelIntersects", **p))
    out["layer45"][k] = d if d is None or "count" in d else {"error": str(d)[:120]}
json.dump(out, open(sys.argv[1], "w")); print(out["layer45"], STATS)
