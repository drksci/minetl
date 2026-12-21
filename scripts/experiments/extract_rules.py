"""Experimental, not wired into the pipeline. Procedural (regex / lexicon / crosswalk) extractors for the values the
pipeline would otherwise ask a model for. Pure functions plus a CLI that runs them over the Queensland Heritage
Register text (28 MB XML, data.qld.gov.au, CC BY 4.0) and the MINOCC `work_extent` strings, and prints aggregates and
short contexts for hand labelling. No network."""
import re, html, json, sys

FT, FATHOM, CHAIN, YARD, MILE, INCH = 0.3048, 1.8288, 20.1168, 0.9144, 1609.344, 0.0254
UNITS = {"ft": FT, "feet": FT, "foot": FT, "'": FT, "fathom": FATHOM, "fathoms": FATHOM, "fm": FATHOM, "chain": CHAIN, "chains": CHAIN,
         "yard": YARD, "yards": YARD, "yd": YARD, "yds": YARD, "mile": MILE, "miles": MILE, "m": 1.0, "metre": 1.0, "metres": 1.0,
         "meter": 1.0, "meters": 1.0, "km": 1000.0, "kilometre": 1000.0, "kilometres": 1000.0, "inch": INCH, "inches": INCH}
NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
UNIT = r"(feet|foot|ft|fathoms?|fm|chains?|yards?|yds?|miles?|metres|metre|meters|meter|kilometres|kilometre|km|m)\b"
MEAS = re.compile(NUM + r"\s*[- ]?\s*" + UNIT, re.I)

def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()

def to_m(v, u):
    return float(v.replace(",", "")) * UNITS[u.lower().rstrip(".")]

# --- MINOCC work_extent: "107 LONG, 2 WIDE AND 120 DEEP", "~453 DEEP", "46k LONG, 600 WIDE AND >35 DEEP", "1000M DEEP. ..."
WE = re.compile(r"(?P<cmp>[<>~]?)\s*(?P<n>\d+(?:\.\d+)?)\s*(?P<k>k|km|m|M)?\s*(?:METRES?|M)?\s*(?P<dim>LONG|WIDE|DEEP|HIGH|THICK|DIA|L|W|D|H)\b", re.I)
def work_extent(s):
    out = {}
    for m in WE.finditer(s or ""):
        v = float(m["n"]) * (1000 if (m["k"] or "").lower() in ("k", "km") else 1)
        d = {"LONG": "length_m", "L": "length_m", "WIDE": "width_m", "W": "width_m", "DEEP": "depth_m", "D": "depth_m", "HIGH": "height_m", "H": "height_m", "THICK": "thickness_m", "DIA": "diameter_m"}[m["dim"].upper()]
        out.setdefault(d, v)
    return out

# --- narrative measures with a role word near the number
ROLE = [
 ("depth", re.compile(r"(sunk|sinking|sank|depth|deep|down to|to a depth|bottomed|bottom at|reached|winze)", re.I)),
 ("length", re.compile(r"(driven|driving|drive|tunnel|adit|long|length|crosscut|cross-cut|extending|extended)", re.I)),
 ("height", re.compile(r"(high|height|headframe|stack|chimney|tall)", re.I)),
]
def measures(text, win=70):
    """candidate (value_m, unit_as_written, role, context)"""
    res = []
    for m in MEAS.finditer(text):
        u = m.group(2)
        # a bare "m" after a digit that is part of "min"/"mm" is excluded by \b; skip years and money by context
        ctx = text[max(0, m.start() - win): m.end() + win]
        left = text[max(0, m.start() - win): m.start() + 1]
        right = text[m.end(): m.end() + win]
        role = "unknown"
        for name, rx in ROLE:
            if rx.search(left[-45:]) or rx.search(right[:35]):
                role = name; break
        try:
            res.append((round(to_m(m.group(1), u), 2), m.group(0), role, ctx))
        except KeyError:
            pass
    return res

# --- discovery / opening year
YEAR = r"(1[6-9]\d\d|20[0-2]\d)"
DISC = re.compile(r"(discover(?:ed|y)|first (?:found|worked|taken up|pegged)|pegged|opened|commenced|began|started|established|floated|formed|taken up)[^.]{0,80}?\b" + YEAR, re.I)
def years(text):
    return [(m.group(1).lower(), int(m.group(2)), text[max(0, m.start() - 20): m.end() + 20]) for m in DISC.finditer(text)]

# --- working types lexicon (word -> canonical), "winze" folded into SHAFT with a note
WT = {"shaft": "SHAFT", "shafts": "SHAFT", "winze": "SHAFT", "adit": "ADIT", "adits": "ADIT", "portal": "PORTAL", "incline": "DECLINE",
      "decline": "DECLINE", "open cut": "OPEN_CUT", "open-cut": "OPEN_CUT", "opencut": "OPEN_CUT", "open pit": "OPEN_CUT", "tunnel": "ADIT",
      "dredge": "ALLUVIAL", "sluic": "ALLUVIAL", "alluvial": "ALLUVIAL", "deep lead": "ALLUVIAL", "tailings": "TAILINGS", "battery": "MILL",
      "smelter": "SMELTER", "stope": "STOPE", "tramway": "TRAMWAY"}
def working_types(text):
    t = text.lower(); found = set()
    for k, v in WT.items():
        if re.search(r"\b" + re.escape(k), t): found.add(v)
    return sorted(found)

# --- tenure and report references
LEASE = re.compile(r"\b(ML|M\.L\.|GML|MDL|EPM|EPC|MC|PMC|CML|MLA|AUTHORITY TO PROSPECT|ATP|MIN CLAIM|GOLD LEASE|GL|PC)\s*\.?\s*(\d{1,6})\b", re.I)
CR = re.compile(r"\b(?:CR|QDEX|GSQ RECORD|GSQ)\s*[-#]?\s*(\d{3,6})\b", re.I)
def lease_refs(t):
    return sorted({f"{m.group(1).upper().replace('.', '')} {int(m.group(2))}" for m in LEASE.finditer(t or "")})
def report_refs(t):
    return sorted({m.group(1) for m in CR.finditer(t or "")})

# --- context gate: a measurement or year only counts when the sentence is about a mine working
GATE = re.compile(r"\b(shaft|sunk|sinking|winze|adit|drive|driven|reef|lode|level|mine|workings|stope|decline|incline|lease|claim|deposit|ore)\b", re.I)
def sentences(text):
    return re.split(r"(?<=[.;!?])\s+(?=[A-Z\[])", text)
def gated_measures(text):
    """depth/length candidates from sentences that pass GATE; dual units ('900ft (274m)') keep the first"""
    out = []
    for s in sentences(text):
        if not GATE.search(s): continue
        seen = []
        for v, w, role, ctx in measures(s, win=60):
            if any(abs(v - x) / max(v, 1) < 0.03 for x in seen): continue
            seen.append(v); out.append((v, w, role, s[:200]))
    return out
def gated_years(text):
    out = []
    for s in sentences(text):
        if GATE.search(s):
            for m in DISC.finditer(s): out.append((m.group(1).lower(), int(m.group(2)), s[:160]))
    return out

# --- production figures: "<n> tons/tonnes/oz/ounces/lb [of] <commodity>" with conversion to tonnes / troy ounces
PROD = re.compile(NUM + r"\s*(long tons?|tons?|tonnes?|t|ounces|oz|lbs?|pounds|cwt|kg|kilograms)\b[^.;]{0,25}?\b(gold|tin|copper|silver|lead|zinc|tungsten|wolfram|bismuth|coal|black tin)\b", re.I)
TO_T = {"ton": 1.01605, "tons": 1.01605, "long ton": 1.01605, "long tons": 1.01605, "tonne": 1.0, "tonnes": 1.0, "t": 1.0, "lb": 0.000453592, "lbs": 0.000453592, "pound": 0.000453592, "pounds": 0.000453592, "cwt": 0.0508, "kg": 0.001, "kilograms": 0.001}
def production(text):
    out = []
    for s in sentences(text):
        if not GATE.search(s) and not re.search(r"\b(produc|yield|crush|smelt|treat|output|won|recover)", s, re.I): continue
        for m in PROD.finditer(s):
            if not m.group(3) or m.group(3).lower() in ("ore",): continue
            u = m.group(2).lower(); v = float(m.group(1).replace(",", ""))
            if u in ("oz", "ounces"): out.append((v, "troy_oz", m.group(3).lower(), s[:170]))
            elif u in TO_T: out.append((round(v * TO_T[u], 2), "t", m.group(3).lower(), s[:170]))
    return out
COMMS = {"tin": "SN", "gold": "AU", "copper": "CU", "silver": "AG", "lead": "PB", "zinc": "ZN", "tungsten": "W", "wolfram": "W", "wolframite": "W", "bismuth": "BI", "coal": "COAL", "antimony": "SB", "arsenic": "AS", "cassiterite": "SN", "molybdenum": "MO", "manganese": "MN", "uranium": "U", "iron": "FE"}
def commodities(text):
    t = text.lower()
    return sorted({v for k, v in COMMS.items() if re.search(r"\b" + k + r"\b", t)})
