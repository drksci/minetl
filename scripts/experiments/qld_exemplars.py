"""Experimental. Builds docs/research/qld-exemplars.yaml from the registry (data/gold) plus the hand-written
reasons below. Not wired into the pipeline. Run: uv run python scripts/experiments/qld_exemplars.py"""
import duckdb, yaml

WHY = {
 "AMA-AV7MT7WMSC": ("Irvinebank", "Pipeline exemplar (SPEC-PIPELINE 13): tin, 1880s-1990s, shafts and adits, depth 453 m, heritage-listed headframe, 3 GSQ reports found by keyword."),
 "AMA-CXS2XQ2XDJ": ("Irvinebank", "Tin, 2 km E; has length 120 m and depth 80 m, production years 1903-1986; 4 source members including GA MineView."),
 "AMA-KDCNUEQVIU": ("Irvinebank", "Tin and tungsten, 2.5 km S; length 107 m, width 2 m, depth 120 m; GPS-fixed position (10 m)."),
 "AMA-YAITACYFT7": ("Irvinebank", "Small unnamed prospect (one pit, one source) 110 m from Vulcan: the case where a name cannot link and only position or lease can."),
 "AMA-6BRAKYAT7P": ("Palmer River", "Alluvial gold, 1873 rush field; only alluvial working type among the set; 4 members; worked 1926-1936; remote."),
 "AMA-5UCUTNYMQ3": ("Herberton", "Alluvial and shaft tin (deep lead), 6 working types, a mixed surface/underground site; Herberton Historical Village and heritage-listed Great Northern Mine are nearby."),
 "AMA-SXK6BX46QG": ("Chillagoe", "Copper (and lead/silver) feeding the heritage-listed Chillagoe Smelters; open cut + shaft + trench; width/length 140 m."),
 "AMA-TOR7FQTBYX": ("Charters Towers", "Deep reef gold, 380 m, decline; worked to 1998; very large number of historic reports and a town of heritage places."),
 "AMA-VUU535WB2D": ("Ravenswood", "Gold reef, open cut + underground, 1917-2016, depth 450 m, still operating: modern company reports and ASX announcements."),
 "AMA-SQN6DMLOIK": ("Gympie", "Gold, depth 1000 m, shafts and decline, worked 1886-2008, 43 heritage entries mention Gympie; richest documentation of the set."),
 "AMA-H4RX4557EW": ("Mount Morgan", "Gold-copper, size class 5 (largest), 1882-1990, adits, declines, tailings, stockpiles; heritage-listed mine site."),
 "AMA-73FQXMWUT5": ("Croydon", "Gold, western Queensland, 1981-1990 modern reworking of 1890s field; open cut + shafts."),
 "AMA-73U2ELNXKV": ("Kidston", "Large modern open-cut gold (316 m), 1907-2002, later a pumped-hydro project: recent company and ASX material."),
 "AMA-A6I4KLSWU6": ("Jeebropilly", "Coal (and bentonite) example: 5 members incl. the coal source, open cut, 1998-2010, still listed OPERATING."),
 "AMA-2DDDYEZJO6": ("Simpson Desert margin", "Almost no records: one source, unnamed, uranium, no depth, no locality, no dates."),
}
GROUPS = [{"id": "GROUP-IRVINEBANK", "name": "Irvinebank field", "bbox": [145.15, -17.48, 145.27, -17.39],
  "why": "Tin field with 376 registry sites in the bbox: the group-membership and field-level report case (annual EPM reports covering the whole field)."}]
con = duckdb.connect()
ids = list(WHY)
l = ",".join(f"'{i}'" for i in ids)
rows = con.execute(f"""select ama_id,name,anchor_site_uid,lon,lat,primary_commodity_code,member_count,size_class,depth_m,length_m,
 working_types,sources,has_production,first_worked_year,last_worked_year from 'data/gold/sites/AU/AU-QLD.parquet' where ama_id in ({l})""").fetchall()
out = []
for r in rows:
    f, why = WHY[r[0]]
    out.append(dict(ama_id=r[0], name=r[1], area=f, minocc_site_no=int(r[2].split(":")[1]), lon=r[3], lat=r[4], commodity=r[5],
      members=r[6], size_class=r[7], depth_m=r[8], length_m=r[9], working_types=r[10], sources=r[11], has_production=r[12],
      worked=[r[13], r[14]], why=why))
order = {i: n for n, i in enumerate(ids)}
out.sort(key=lambda d: order[d["ama_id"]])
doc = {"purpose": "Queensland exemplar set for enrichment yield measurement and procedural-extraction trials (docs/research/qld-exemplars-and-extraction.md). Chosen for diversity of commodity, era, working type, size, data richness and source mix.",
       "chosen": "2026-12-21", "sites": out, "groups": GROUPS}
yaml.safe_dump(doc, open("docs/research/qld-exemplars.yaml", "w"), sort_keys=False, width=140, allow_unicode=True)
print(len(out))
