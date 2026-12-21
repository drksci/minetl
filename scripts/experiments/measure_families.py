"""Experimental. Name-family and distance rules for 'related sites / group' inside 1.5 km of the three Irvinebank test
sites. Prints families found by (R1) same normalised full name and (R2) same first word (stoplist applied)."""
import duckdb, re, collections, math
con = duckdb.connect()
rows = con.execute("""select ama_id,name,lon,lat from 'data/gold/sites/AU/AU-QLD.parquet'
  where lon between 145.17 and 145.24 and lat between -17.46 and -17.41""").fetchall()
T = {"AMA-AV7MT7WMSC": "VULCAN TIN", "AMA-CXS2XQ2XDJ": "GOVERNOR NORMAN", "AMA-KDCNUEQVIU": "GREAT SOUTHERN TIN"}
cent = {r[0]: (r[2], r[3]) for r in rows if r[0] in T}
def d(a, b): return 111320 * math.hypot((a[0]-b[0]) * math.cos(math.radians(17.43)), a[1]-b[1])
near = [r for r in rows if any(d((r[2], r[3]), c) <= 1500 for c in cent.values())]
named = [r for r in near if not r[1].startswith("UNNAMED")]
print("within 1.5 km of a test site:", len(near), "named:", len(named), "unnamed:", len(near) - len(named))
def norm(n): return re.sub(r"\b(NO\.?\s*\d+|\d+)\b", "", re.sub(r"[?']", "", n.upper())).strip()
STOP = {"MOUNT", "WHITE", "LADY", "OLD", "NEW", "LITTLE", "GREAT", "THE", "ST", "SAINT", "NORTH", "SOUTH", "EAST", "WEST", "UNION", "UNITED"}
r1 = collections.defaultdict(list); r2 = collections.defaultdict(list)
for r in named:
    r1[norm(r[1])].append(r[1])
    w = norm(r[1]).split()
    if w: r2[w[0]].append(r[1])
f1 = {k: v for k, v in r1.items() if len(v) > 1}
f2 = {k: v for k, v in r2.items() if len(v) > 1 and k not in STOP}
print("R1 same-normalised-name families:", {k: len(v) for k, v in f1.items()})
print("R2 same-first-word families:", {k: v for k, v in f2.items()})
