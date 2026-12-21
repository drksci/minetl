"""Experimental. Builds docs/research/irvinebank-candidates.yaml (metadata only: no file contents, no page text) from the
probe outputs. Inputs (env AMA_EXP_SCRATCH, default the session scratch directory): pool.json (GSQ candidates with my
hand labels applied by prec.py rules), her/rows.json, csv/leases.csv, csv/accidents.csv."""
import os, json, csv, re, yaml, math
S = os.environ.get("AMA_EXP_SCRATCH", "/private/tmp/claude-501/s/839328701360/scratchpad")
SITES = {"AMA-AV7MT7WMSC": ("VULCAN TIN", 145.196235, -17.426785, "vulcan"), "AMA-CXS2XQ2XDJ": ("GOVERNOR NORMAN", 145.223254, -17.428121, "governor norman"),
         "AMA-KDCNUEQVIU": ("GREAT SOUTHERN TIN", 145.202163, -17.448117, "great southern")}
ABOUT = {"AMA-AV7MT7WMSC": {"cr015690"}, "AMA-CXS2XQ2XDJ": {"cr014454"}, "AMA-KDCNUEQVIU": {"cr019584"}}
FIELD = {"cr000235", "cr002191", "cr002594", "cr022147", "cr030464", "cr031730", "cr032160", "cr032158", "cr032159"}
NEIGH = {"cr014477", "cr014288"}
items = []
def add(**k): items.append(k)
P = json.load(open(f"{S}/pool.json"))
for i, v in sorted(P.items()):
    d = v["d"]
    for site, ms in v["m"].items():
        if not any(m in ms for m in ("name", "name_area", "locality", "fp<=1000")): continue
        if any(i in a for a in ABOUT.values()):
            lab = "about" if i in ABOUT[site] else "neighbour"
        elif i in FIELD or re.match(r"EPM (14741|14016|16231)", d.get("permit") or "") or (i.startswith("mr") and "Irvinebank" in d["title"]): lab = "field"
        elif i in NEIGH: lab = "neighbour"
        else: lab = "unrelated_or_unknown"
        meth = "NAME_PLACE" if ("name" in ms or "name_area" in ms) else ("NAME_PLACE_FIELD" if "locality" in ms else "FOOTPRINT")
        conf = {"about": 0.9, "field": 0.4, "neighbour": 0.2, "unrelated_or_unknown": 0.05}[lab]
        host = "geoscience.data.qld.gov.au"
        add(system="gsq_open_data_portal", id=i, url=f"https://{host}/dataset/{i}", title=d["title"], date=d["date"],
            kind="map_collection" if d["type"] == "map-collection" else "report", licence="CC-BY-4.0", site=site, match_method=meth + "|" + "+".join(ms),
            relation=lab, confidence=conf, hand_label="title and permit field read by hand (see research doc)")
H = json.load(open(f"{S}/her/rows.json"))
for r in H:
    if r["place_ref"] in ("600681", "600679"):
        site = "AMA-AV7MT7WMSC" if r["place_ref"] == "600681" else "field:Irvinebank"
        add(system="queensland_heritage_register", id=r["place_ref"], url=f"https://apps.des.qld.gov.au/heritage-register/detail/?id={r['place_ref']}", title=r["name"],
            date=r["register_entry_date"][:10], kind="heritage_listing", licence="CC-BY-4.0", site=site, match_method="NAME_PLACE", relation="about" if r["place_ref"] == "600681" else "field", confidence=0.8 if r["place_ref"] == "600681" else 0.4,
            hand_label="place name equals site name and suburb is Irvinebank")
A = list(csv.DictReader(open(f"{S}/csv/accidents.csv", encoding="utf-8", errors="replace")))
for sid, (nm, lon, lat, kw) in SITES.items():
    rows = [a for a in A if kw in (a["Name Of Mine"] or "").lower()]
    if rows:
        yrs = sorted({a["Year"] for a in rows if a["Year"]})
        add(system="slq_mining_accidents_index", id=f"{len(rows)} rows", url="https://www.data.qld.gov.au/dataset/slq-queensland-mining-accidents-1882-1945", title=f"Mining accident records naming '{kw}' (rows: {len(rows)}; years {yrs[0]}-{yrs[-1]})",
            date=None, kind="dataset_rows", licence="CC-BY-4.0", site=sid, match_method="NAME_PLACE" if sid == "AMA-AV7MT7WMSC" else "NAME_ONLY", relation="about", confidence=0.8 if sid == "AMA-AV7MT7WMSC" else 0.5,
            hand_label="Vulcan rows all geocoded within 1.5 km of the site; Governor Norman rows carry no coordinates")
L = list(csv.DictReader(open(f"{S}/csv/leases.csv", encoding="utf-8", errors="replace")))
vl = [r for r in L if re.search("vulcan", r["Last name/Company"] or "", re.I) and r["Locality"].strip() in ("Walsh and Tinaroo", "Walsh", "Herberton")]
add(system="qsa_mineral_leases_index", id=f"{len(vl)} rows", url="https://www.data.qld.gov.au/dataset/mineral-leases-1871-to-1940", title=f"Mineral lease index entries for 'Vulcan' companies in Walsh/Tinaroo/Herberton (leases {', '.join(sorted({r['Lease No'] for r in vl})[:6])}...)",
    date=None, kind="dataset_rows", licence="CC-BY-4.0", site="AMA-AV7MT7WMSC", match_method="NAME_PLACE", relation="about_or_neighbour (Vulcan Hope Tin Mining Co rows included)", confidence=0.5, hand_label="company name only; not checked against lease plans")
add(system="wikipedia", id="Vulcan_Mine", url="https://en.wikipedia.org/wiki/Vulcan_Mine", title="Vulcan Mine", date=None, kind="encyclopedia_article", licence="CC-BY-SA-4.0", site="AMA-AV7MT7WMSC", match_method="NAME_PLACE", relation="about", confidence=0.8, hand_label="top search hit; article derives from the heritage entry")
add(system="wikipedia", id="Irvinebank_State_Treatment_Works", url="https://en.wikipedia.org/wiki/Irvinebank_State_Treatment_Works", title="Irvinebank State Treatment Works", date=None, kind="encyclopedia_article", licence="CC-BY-SA-4.0", site="field:Irvinebank", match_method="NAME_PLACE", relation="field", confidence=0.4, hand_label="top hit for Governor Norman search; field-level")
add(system="ga_mineral_deposits_pid", id="334349", url="https://linkeddata.pid.geoscience.gov.au/collections/mi/items/334349", title="Governor Norman (GA mineral deposit record, synonym Kelly Norman)", date=None, kind="record", licence="CC-BY-4.0", site="AMA-CXS2XQ2XDJ", match_method="SOURCE_KEY", relation="about", confidence=1.0, hand_label="already a registry member (au_nat_deposits:334349)")
add(system="qld_gov_web", id="irvinebank-remediation", url="https://www.qld.gov.au/environment/land/management/abandoned-mines/remediation-projects/irvinebank", title="Irvinebank tailings storage facility and state treatment works", date=None, kind="web_page", licence="not_stated", site="field:Irvinebank", match_method="WEB_SEARCH", relation="field", confidence=0.3, hand_label="one harness web search; indicative only")
yaml.safe_dump({"purpose": "Candidate items for the Irvinebank test set; metadata only. Produced by scripts/experiments (probe_gsq.py, build_candidates.py); relation = my hand label from title/permit.", "count": len(items), "items": items},
               open("docs/research/irvinebank-candidates.yaml", "w"), sort_keys=False, width=160, allow_unicode=True)
print(len(items))
