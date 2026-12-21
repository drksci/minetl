"""Experimental. Coverage of the procedural work_extent parser over all MINOCC rows in bronze, and agreement with the
registry's existing depth/length values. Prints aggregates and a small seeded sample of residual strings."""
import sys, os, glob, json, random, duckdb, collections
sys.path.insert(0, os.path.dirname(__file__))
from extract_rules import work_extent, measures
con = duckdb.connect()
fs = json.dumps(glob.glob("data/bronze/au_qld_minocc/*.parquet"))
rows = con.execute(f"select site_no, work_extent, work_extent_comments from read_parquet({fs})").fetchall()
reg = {r[0]: r[1:] for r in con.execute("select split_part(anchor_site_uid,':',2), depth_m, length_m, width_m from 'data/gold/sites/AU/AU-QLD.parquet' where anchor_site_uid like 'au_qld_minocc:%'").fetchall()}
ne = [r for r in rows if r[1] and r[1].strip()]
print("rows", len(rows), "work_extent non-empty", len(ne), "comments non-empty", sum(1 for r in rows if r[2] and r[2].strip()))
parsed = [(r, work_extent(r[1])) for r in ne]
ok = [p for p in parsed if p[1]]
print("parsed >=1 dimension", len(ok), f"{len(ok)/len(ne):.1%}", "dims", collections.Counter(k for p in ok for k in p[1]))
agree = dis = missing = 0
for (r, d) in ok:
    g = reg.get(str(r[0]))
    if not g: missing += 1; continue
    for k, i in (("depth_m", 0), ("length_m", 1), ("width_m", 2)):
        if k in d:
            if g[i] is None: dis += 1
            elif abs(g[i] - d[k]) < 0.01 * max(1, d[k]): agree += 1
            else: dis += 1
print("agreement with registry values (dimension-level): agree", agree, "differ_or_registry_null", dis, "no registry row", missing)
random.seed(7)
resid = [r[1] for r, d in parsed if not d]
print("unparsed non-empty", len(resid)); 
for s in random.sample(resid, min(25, len(resid))): print("  U|", s[:110])
rows2 = [(r[1], d) for r, d in ok if len(r[1]) > 0]
for s, d in random.sample(rows2, 25): print("  P|", s[:90], "->", d)
