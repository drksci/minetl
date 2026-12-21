"""Experimental. Counts per AbandonedMines MapServer layer within 1.5 km of each exemplar, and layer 45 by minocc_id.
One request at a time, cached (see polite.py). Writes JSON to the path in argv[1]."""
import sys, json, yaml, os
sys.path.insert(0, os.path.dirname(__file__))
import polite
polite.GAP = 1.5
from polite import getj, STATS
QS = "https://spatial-gis.information.qld.gov.au/arcgis/rest/services/GeoscientificInformation/AbandonedMines/MapServer"
ex = yaml.safe_load(open("docs/research/qld-exemplars.yaml"))
s, meta = getj(QS, {"f": "json"})
layers = [(l["id"], l["name"]) for l in meta["layers"]]
fields = {}
for lid, _ in layers:
    s, d = getj(f"{QS}/{lid}", {"f": "json"})
    fields[lid] = [f["name"] for f in d["fields"]] if d else None
res = {"layers": layers, "fields": fields, "counts": {}, "by_minocc_id": {}}
def count(lid, **p):
    s, d = getj(f"{QS}/{lid}/query", dict(f="json", returnCountOnly="true", **p))
    return d.get("count") if d else None
for site in ex["sites"]:
    key = site["ama_id"]
    geom = f'{site["lon"]},{site["lat"]}'
    res["counts"][key] = {}
    for lid, _ in layers:
        res["counts"][key][lid] = count(lid, geometry=geom, geometryType="esriGeometryPoint", inSR=4326,
                                         spatialRel="esriSpatialRelIntersects", distance=1500, units="esriSRUnit_Meter")
    for lid, _ in layers:
        f = fields[lid] or []
        if "minocc_id" in f:
            res["by_minocc_id"].setdefault(key, {})[lid] = count(lid, where=f"minocc_id = {site['minocc_site_no']}")
    json.dump(res, open(sys.argv[1], "w"))
    print(key, STATS, flush=True)
