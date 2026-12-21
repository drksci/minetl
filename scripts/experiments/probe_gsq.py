"""Experimental. gsq_report_search yield per exemplar: name phrase, name+area phrase, point footprint (ext_bbox).
Full package records (needed for permit, owner, resources); cached; one request at a time. Output JSON in argv[1]."""
import sys, json, yaml, os, re
sys.path.insert(0, os.path.dirname(__file__))
import polite
from polite import getj, STATS
G = "https://geoscience.data.qld.gov.au/api/3/action/package_search"

def slim(r):
    gj = r.get("GeoJSONextent") or r.get("spatial")
    try: g = json.loads(gj) if isinstance(gj, str) else gj
    except Exception: g = None
    fm = {}
    for x in r.get("resources", []):
        k = (x.get("format") or "?").lower(); fm[k] = fm.get(k, 0) + 1
    return dict(id=r["name"], title=r["title"], type=r.get("type"), rtype=(r.get("georesource_report_type") or "").rsplit("/", 1)[-1],
        date=r.get("open_file_date") or r.get("dataset_completion_date"), permit=r.get("resource_authority_permit"), owner=r.get("owner"),
        lic=r.get("license_id"), fmts=fm, nres=len(r.get("resources", [])), geom=g,
        sizes=sum(int(x.get("size") or 0) for x in r.get("resources", [])),
        resources=[(x.get("format"), x.get("name"), x.get("size")) for x in r.get("resources", [])])

def search(**p):
    s, d = getj(G, p)
    if not d or not d.get("success"): return None, []
    return d["result"]["count"], [slim(r) for r in d["result"]["results"]]

if __name__ == "__main__":
    ex = yaml.safe_load(open("docs/research/qld-exemplars.yaml"))
    out = {}
    for s in ex["sites"]:
        nm = s["name"]; area = s["area"]
        o = {"name": nm}
        if not nm.startswith("UNNAMED"):
            core = re.sub(r"[?]", "", nm).strip()
            o["name_only"] = search(q=f'title:"{core}"', fq="type:report", rows=40)
            o["name_area"] = search(q=f'"{core}" AND "{area}"', fq="type:report", rows=40)
        o["point_bbox"] = search(q="*:*", ext_bbox=f'{s["lon"]-0.001},{s["lat"]-0.001},{s["lon"]+0.001},{s["lat"]+0.001}', fq="type:report", rows=100)
        out[s["ama_id"]] = o
        json.dump(out, open(sys.argv[1], "w"))
        print(s["ama_id"], o.get("name_only", [None])[0], o.get("name_area", [None])[0], o["point_bbox"][0], STATS, flush=True)
