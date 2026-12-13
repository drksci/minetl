"""Build docs/ux/data/sites.json for the explorer prototype.

Run from the repo root:  uv run python docs/ux/build_data.py
Reads gold sites with DuckDB and the commodity ontology; writes parallel arrays.
Prints aggregates only.
"""
import json
from collections import Counter
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/ux/data/sites.json"
GROUP_ORDER = ["precious", "base", "battery", "rare_earth", "industrial", "energy", "other"]
STATE_NAMES = {"AU-NSW": "New South Wales", "AU-VIC": "Victoria", "AU-QLD": "Queensland", "AU-SA": "South Australia",
               "AU-WA": "Western Australia", "AU-TAS": "Tasmania", "AU-NT": "Northern Territory", "AU-ACT": "Australian Capital Territory"}

terms = yaml.safe_load((ROOT / "catalog/ontology/commodity.yaml").read_text())["terms"]
con = duckdb.connect()
rows = con.execute(
    f"""select ama_id, name, status, commodity_codes, lon, lat, admin1, is_legacy, discovery_year, has_production
        from read_parquet('{ROOT}/data/gold/sites/*/*.parquet') where country is not null order by ama_id"""
).fetchall()

# commodity table: ontology terms first (all 98), then unknown codes as group "other"
codes_seen = Counter(c for r in rows for c in (r[3] or []))
commodities = [{"code": k, "name": v["name"], "group": v["category"]} for k, v in terms.items()]
index = {c["code"]: i for i, c in enumerate(commodities)}
unknown = sorted(c for c in codes_seen if c not in index)
for c in unknown:
    index[c] = len(commodities)
    commodities.append({"code": c, "name": c, "group": "other"})
assert all(c["group"] in GROUP_ORDER for c in commodities)

statuses = sorted({r[2] or "UNKNOWN" for r in rows})
admins = sorted({r[6] for r in rows if r[6]})
admin_tab = [{"code": a, "name": STATE_NAMES.get(a, a)} for a in admins] + [{"code": "", "name": "Unassigned"}]
a_idx = {a["code"]: i for i, a in enumerate(admin_tab)}

d = {k: [] for k in ["id", "name", "lon", "lat", "st", "ad", "leg", "prod", "yr", "cm"]}
for aid, name, status, codes, lon, lat, adm, leg, yr, prod in rows:
    d["id"].append(aid)
    d["name"].append(name or "")
    d["lon"].append(round(lon, 5)); d["lat"].append(round(lat, 5))
    d["st"].append(statuses.index(status or "UNKNOWN"))
    d["ad"].append(a_idx[adm or ""])
    d["leg"].append(1 if leg else 0)
    d["prod"].append(0 if prod is None else (1 if prod else 2))   # 0 not stated, 1 yes, 2 no
    d["yr"].append(yr)
    d["cm"].append(sorted({index[c] for c in (codes or [])}))
out = {"n": len(rows), "groups": GROUP_ORDER, "commodities": commodities, "statuses": statuses, "admin1": admin_tab, **d}
OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))

matched = sum(v for k, v in codes_seen.items() if k in terms)
print(f"sites {len(rows)}; file {OUT.stat().st_size/1e6:.2f} MB")
print(f"commodity terms in data: {len(codes_seen)} distinct; matched ontology {sum(1 for k in codes_seen if k in terms)}; other {len(unknown)}"
      f" (mentions: matched {matched}, other {sum(codes_seen[c] for c in unknown)})")
print(f"ontology terms: {len(terms)}; with >=1 site: {sum(1 for k in terms if k in codes_seen)}")
print("with year", sum(1 for y in d['yr'] if y), "legacy", sum(d['leg']), "has_production true", d['prod'].count(1))
print("states", {admin_tab[i]["name"]: d["ad"].count(i) for i in range(len(admin_tab))})
