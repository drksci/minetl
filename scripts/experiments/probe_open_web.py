"""Experimental. wikipedia_wikidata, thesis_search (OpenAlex, JCU ResearchOnline), measured per exemplar with one
search each; top-3 titles kept (metadata only). Output JSON in argv[1]."""
import sys, json, yaml, os, re
sys.path.insert(0, os.path.dirname(__file__))
from polite import getj, get, STATS
ex = yaml.safe_load(open("docs/research/qld-exemplars.yaml"))
out = {}
for s in ex["sites"]:
    nm = re.sub(r"[?]", "", s["name"]).title(); area = s["area"]
    o = {}
    if s["name"].startswith("UNNAMED"):
        q = f"{area} mine Queensland"
    else:
        q = f'{nm} mine {area} Queensland'
    st, d = getj("https://en.wikipedia.org/w/api.php", dict(action="query", list="search", srsearch=q, srlimit=3, format="json", srprop="size|snippet"))
    o["wikipedia"] = [(x["title"], x["size"]) for x in d["query"]["search"]] if d and "query" in d else None
    o["wikipedia_total"] = d["query"]["searchinfo"]["totalhits"] if d and "query" in d else None
    st, d = getj("https://www.wikidata.org/w/api.php", dict(action="wbsearchentities", search=f"{nm} mine" if not s["name"].startswith("UNNAMED") else area, language="en", limit=3, format="json"))
    o["wikidata"] = [(x["id"], x.get("label"), x.get("description")) for x in d.get("search", [])] if d else None
    st, d = getj("https://api.openalex.org/works", {"search": f'{nm} {area}' if not s["name"].startswith("UNNAMED") else area, "per-page": 3, "select": "id,title,publication_year,type"})
    o["openalex"] = [(x["title"], x["publication_year"], x["type"]) for x in d.get("results", [])] if d else None
    o["openalex_total"] = d["meta"]["count"] if d else None
    out[s["ama_id"]] = o
    json.dump(out, open(sys.argv[1], "w"))
    print(s["ama_id"], o["wikipedia_total"], o["openalex_total"], STATS, flush=True)
