"""Experimental. Title and resource-name rules on the Irvinebank-field GSQ package metadata (JSON from probe: argv[1]).
Prints aggregates: permit refs from titles vs the record's own permit field; report-type code coverage and a title
rule for the rest; resource-name rule for plan/figure vs body/text."""
import sys, os, json, re, collections
sys.path.insert(0, os.path.dirname(__file__))
from extract_rules import lease_refs
D = json.load(open(sys.argv[1]))
rep = [d for d in D if d["type"] == "report"]
def norm_permit(s):
    out = set()
    for part in re.split(r",\s*(?=[A-Z]{2,4} \d)", s or ""):
        for m in re.finditer(r"([A-Z]{2,4})\s*(\d+)", part): out.add(f"{m.group(1)} {int(m.group(2))}")
    return out
# titles list a prefix once: "ML 3803, 3823, 3851" -> carry the prefix
def title_refs(t):
    out = set(); pre = None
    head = re.split(r"\b(?:REPORT|ANNUAL|FINAL|PROSPECT|TIN|GEOLOGICAL|DRILLING)\b", t.upper(), 1)[0]
    for tok in re.findall(r"(ML|EPM|EPC|MDL|MC|GL|ATP|PL)\s*(\d+(?:-\d+)?)|(?<![A-Z])(\d{3,6})(?:-(\d+))?", head):
        if tok[0]: pre = tok[0]; out.add(f"{pre} {int(tok[1].split('-')[0])}")
        elif pre and tok[2]: out.add(f"{pre} {int(tok[2])}")
    return out
both = ex = sup = sub = 0; withp = 0
for d in rep:
    p = norm_permit(d["permit"]); t = title_refs(d["title"])
    if p: withp += 1
    if p and t:
        both += 1
        if p == t: ex += 1
        elif t < p: sub += 1
        elif p < t: sup += 1
print("reports", len(rep), "with permit field", withp, "with permit and title refs", both, "title==field", ex, "title subset", sub, "title superset", sup)
print("report type code present", sum(1 for d in rep if d["rtype"]), collections.Counter(d["rtype"] for d in rep).most_common(8))
# title rule for report type
def title_type(t):
    u = t.upper()
    if "ANNUAL" in u: return "permit-report-annual"
    if "FINAL" in u and "RELINQ" not in u: return "permit-report-final"
    if "RELINQ" in u: return "permit-report-partial-relinquishment"
    if "SIX MONTH" in u or "HALF" in u: return "permit-report-six-month"
    return None
ok = tot = cov = 0
for d in rep:
    if d["rtype"]:
        tt = title_type(d["title"])
        if tt: cov += 1; ok += (tt.split("-relinq")[0] in d["rtype"] or d["rtype"] in tt or (tt == "permit-report-partial-relinquishment" and "relinq" in d["rtype"]))
        tot += 1
print("title rule fires on", cov, "of", tot, "coded reports; agrees with code on", ok)
# resource names: plan-like vs text-like
PLAN = re.compile(r"\b(map|plan|section|log|figure|fig|plate|diagram|drawing|chart|profile|survey|locality|geology|sketch|cross)\b", re.I)
TEXT = re.compile(r"\b(body of report|appendix|text|report|summary|abstract|introduction|ocr extract|statement)\b", re.I)
c = collections.Counter()
for d in rep:
    for fmt, name, size in d["resources"]:
        if not name or fmt in (None, "JSON", "ZIP"): continue
        k = "ocr" if name.upper().startswith("OCR EXTRACT") else ("plan" if PLAN.search(name) else ("text" if TEXT.search(name) else "unclassified"))
        c[(k, (fmt or "").lower())] += 1
tot = sum(c.values()); print("resources classified", tot, {k: sum(v for (kk, _), v in c.items() if kk == k) for k in ("ocr", "plan", "text", "unclassified")})
print("by format for unclassified", {f: v for (k, f), v in c.items() if k == "unclassified"})
