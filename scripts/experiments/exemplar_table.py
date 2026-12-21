"""Experimental. Per-exemplar yield table from the probe outputs (counts only)."""
import os, sys, json, csv, re, yaml
S = os.environ.get("AMA_EXP_SCRATCH", "/private/tmp/claude-501/s/839328701360/scratchpad")
ex = yaml.safe_load(open("docs/research/qld-exemplars.yaml"))
G = json.load(open(f"{S}/gsq_ex.json")); H = json.load(open(f"{S}/her/rows.json"))
A = list(csv.DictReader(open(f"{S}/csv/accidents.csv", encoding="utf-8", errors="replace")))
L = list(csv.DictReader(open(f"{S}/csv/leases.csv", encoding="utf-8", errors="replace")))
W = json.load(open(f"{S}/web.json"))
def area(g):
    xs = []; ys = []
    def f(o):
        if isinstance(o, dict):
            if "coordinates" in o: w(o["coordinates"])
            else: [f(v) for v in o.values()]
        elif isinstance(o, list): [f(v) for v in o]
    def w(c):
        if isinstance(c[0], (int, float)): xs.append(c[0]); ys.append(c[1])
        else: [w(i) for i in c]
    f(g); return (max(xs)-min(xs))*105.5*(max(ys)-min(ys))*111 if xs else None
rows = []
for s in ex["sites"]:
    k = s["ama_id"]; nm = re.sub(r"[?]", "", s["name"]); core = nm.lower()
    un = nm.startswith("UNNAMED")
    g = G[k]; p = g["point_bbox"]
    small = sum(1 for d in p[1] if d["geom"] and (area(d["geom"]) or 1e9) <= 100)
    AREAKW = {"Irvinebank": "irvinebank|vulcan|governor norman|great southern", "Palmer River": "palmer river", "Herberton": "herberton", "Chillagoe": "chillagoe", "Charters Towers": "charters towers", "Ravenswood": "ravenswood", "Gympie": "gympie", "Mount Morgan": "mount morgan", "Croydon": "croydon", "Kidston": "kidston", "Jeebropilly": "jeebropilly"}
    MINEWORD = r"(mine|mining|battery|smelter|dredge|shaft|headframe|treatment works|stamper|tin|gold|copper|water race)"
    her = [r for r in H if s["area"] in AREAKW and re.search(AREAKW[s["area"]], r["name"], re.I) and re.search(MINEWORD, r["name"], re.I)]
    tok = {"vulcan tin": "vulcan", "governor norman": "governor norman", "great southern tin": "great southern"}.get(core, core)
    acc = [a for a in A if not un and tok in (a["Name Of Mine"] or "").lower()]
    area_word = s["area"].lower().split()[0]
    lea = [r for r in L if not un and tok in (r["Last name/Company"] or "").lower()]
    rows.append(dict(id=k, name=s["name"], area=s["area"], gsq_name=g.get("name_only", [None])[0], gsq_name_area=g.get("name_area", [None])[0], gsq_point_total=p[0], gsq_point_le100km2_in_first100=small,
        heritage_name_hits=len(her), accidents_name=len(acc), leases_name=len(lea), wiki_total=W[k]["wikipedia_total"], wiki_top=(W[k]["wikipedia"] or [[None]])[0][0] if W[k]["wikipedia"] else None, openalex_total=W[k]["openalex_total"]))
json.dump(rows, open(f"{S}/ex_table.json", "w"))
for r in rows: print(r["id"][-5:], r["name"][:20].ljust(20), "gsq name", r["gsq_name"], "name+area", r["gsq_name_area"], "point", r["gsq_point_total"], "<=100km2", r["gsq_point_le100km2_in_first100"], "| her", r["heritage_name_hits"], "| acc", r["accidents_name"], "| leases", r["leases_name"], "| wiki", r["wiki_total"], "| oa", r["openalex_total"])
