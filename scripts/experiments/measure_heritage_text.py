"""Experimental. Runs the regex extractors over the mining-related entries of the Queensland Heritage Register XML
(path argv[1]); prints aggregates and a seeded sample of contexts for hand labelling."""
import sys, os, re, json, random, collections
sys.path.insert(0, os.path.dirname(__file__))
from extract_rules import *
import xml.etree.ElementTree as ET
rows = json.load(open(sys.argv[1]))
mine = [r for r in rows if re.search(r"\b(mine|mines|mining|shaft|smelter|battery|stamper|dredge|lode|reef)\b", r["name"] + " " + r["history"], re.I)]
print("entries", len(rows), "mining-related", len(mine))
random.seed(11)
M = []; Y = []; W = collections.Counter(); wt_n = 0
for r in mine:
    t = clean(r["history"] + " " + r["description"])
    for v, w, role, ctx in measures(t): M.append((r["place_ref"], v, w, role, ctx))
    for k, y, ctx in years(t): Y.append((r["place_ref"], k, y, ctx))
    wts = working_types(t)
    if wts: wt_n += 1
    for x in wts: W[x] += 1
print("entries with >=1 measurement", len({m[0] for m in M}), "measurements", len(M), collections.Counter(m[3] for m in M))
print("entries with a discovery/opening year phrase", len({y[0] for y in Y}), "phrases", len(Y))
print("entries with >=1 working-type word", wt_n, dict(W))
print("--- depth-role sample")
for m in random.sample([m for m in M if m[3] == "depth"], 25): print("D|", m[0], m[1], "m |", m[4].replace("\n", " "))
print("--- year sample")
for y in random.sample(Y, 25): print("Y|", y[0], y[1], y[2], "|", y[3])
json.dump({"M": M, "Y": Y}, open(sys.argv[2], "w"))
