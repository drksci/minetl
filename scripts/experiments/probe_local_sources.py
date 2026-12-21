"""Experimental. ozmin_references (GA deposits / MineView / occurrences) and MINOCC-layer remarks, measured from the
bronze parquet already in the repository (no requests). Prints aggregates."""
import duckdb, glob, yaml, json, sys
con = duckdb.connect()
ex = yaml.safe_load(open("docs/research/qld-exemplars.yaml"))
ids = [s["ama_id"] for s in ex["sites"]]
mem = con.execute("select ama_id, source_id, split_part(site_uid, ':', 2) nid from 'data/gold/site_members.parquet' where ama_id in (%s)" % ",".join(f"'{i}'" for i in ids)).fetchall()
def B(src): return "read_parquet(%s)" % json.dumps(glob.glob(f"data/bronze/{src}/*.parquet"))
out = {}
for ama, src, nid in mem:
    o = out.setdefault(ama, {})
    if src == "au_nat_deposits":
        r = con.execute(f"select LINKED_FILES, SYNONYMS, COMPANIES, DEPOSIT_GROUP, GEOLOGIC_AGE from {B(src)} where _native_id='{nid}'").fetchone()
        o["deposits"] = dict(linked_files=r[0], synonyms=r[1], companies=r[2], group=r[3])
    if src == "au_qld_minocc":
        r = con.execute(f"select work_extent, work_extent_comments, group_code, group_name, contact, site_type, date_recorded from {B(src)} where _native_id='{nid}' or site_no='{nid}'").fetchone()
        o["minocc"] = dict(work_extent=r[0], comments=r[1], group_code=r[2], group_name=r[3], contact=r[4], site_type=r[5])
    if src == "au_nat_occurrences":
        r = con.execute(f"select mineName, mineralDepositModel, source from {B(src)} where _native_id='{nid}'").fetchone()
        o["occ"] = dict(mine=r[0], model=r[1], source=r[2])
    if src == "au_nat_mineview":
        r = con.execute(f"select startDate, endDate, owner, source from {B(src)} where _native_id='{nid}'").fetchone()
        o["mineview"] = dict(start=r[0], end=r[1], owner=r[2], source=r[3])
for a in ids:
    o = out.get(a, {})
    print(a, {k: {kk: (str(vv)[:70] if vv not in (None, "") else None) for kk, vv in v.items()} for k, v in o.items()})
# statewide
print("QLD deposits rows", con.execute(f"select count(*), count(*) filter (where LINKED_FILES is not null and LINKED_FILES<>''), count(*) filter (where SYNONYMS is not null and SYNONYMS<>'') from {B('au_nat_deposits')} where STATE='QLD'").fetchone())
print("MINOCC rows, with comments, with group", con.execute(f"select count(*), count(*) filter (where work_extent_comments is not null and work_extent_comments<>''), count(*) filter (where group_code is not null), count(distinct group_code) from {B('au_qld_minocc')}").fetchone())
json.dump(out, open(sys.argv[1], "w"), default=str)
