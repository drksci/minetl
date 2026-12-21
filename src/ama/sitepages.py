"""Page data for the app's index hierarchy (docs/SPEC-APP.md section 3a, D80). R5a: first pages only.

Called by ``ama.pages``; writes, under ``apps/web/public/<assets>/``:

- ``pages/<slug>.json``: one index first page (region, commodity, region by commodity): counts by status and
  depth band, links down, and its first 200 sites in name order, each linking into the explorer until site
  pages exist (R5b).
- ``data/pages/slugs.json``: every index slug (the build prerenders these).
- the index sitemap at the root, and the manifest ``data/pages/manifest.json``: each page's content hash
  (its data, the template version and the schema version), so a run rewrites only pages whose hash changed.

Deterministic: no clock, no randomness, a fixed order everywhere. Words shown come from the vocabularies and the
attribute registry; no source id is written to any page.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import math
import pathlib
import re
from collections import defaultdict
from datetime import date
from xml.sax.saxutils import escape

import duckdb
import pyarrow as pa
import yaml

from . import attributes, config, explore, ids, pagehtml, schema
from .gold import FEATURE_LINK_M

PAGE_SIZE = 200
MIN_LIST = 10  # a list of fewer sites than this has no page of its own
SITEMAP_MAX = 50_000  # URLs per sitemap file
NEARBY_KM, NEARBY_N = 25.0, 8
CONFIDENCE_BANDS = ((0.85, "high"), (0.6, "medium"), (0.0, "low"))  # the word for a confidence; 0 is "not recorded"
RESERVED = {"explore", "assets", "about", "data", "sitemap"}
RESERVED_PREFIXES = ("data-", "model-", "vip", "sitemap")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _num(v: float) -> str:
    return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.1f}"


def _write(path: pathlib.Path, text: str) -> None:
    data = text.encode()
    if not (path.exists() and path.read_bytes() == data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _dump(obj) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False) + "\n"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _range(lo: float | None, hi: float | None) -> str:
    if lo is None and hi is None:
        return ""
    return (
        f"depth {_num(lo)} m"
        if lo == hi or hi is None
        else f"depth {_num(lo)} to {_num(hi)} m"
        if lo is not None
        else f"depth to {_num(hi)} m"
    )


def _bands(m: dict) -> list[dict]:
    """A measure's graduated bands (``working_facet.yaml``), then "not recorded": the chip's label, the page title's
    phrase, the breadcrumb and the slug of each. A value ``v`` falls in band ``bisect_right(edges, v)``."""
    e, adj, noun = m["edges"], m["adjective"], m["noun"]
    out = [
        {"label": f"Under {_num(e[0])} m", "phrase": f"under {_num(e[0])} m {adj}", "slug": f"under-{e[0]:g}-m-{adj}"}
    ]
    out += [
        {
            "label": f"{_num(lo)} to {_num(hi)} m",
            "phrase": f"{_num(lo)} to {_num(hi)} m {adj}",
            "slug": f"{lo:g}-to-{hi:g}-m-{adj}",
        }
        for lo, hi in zip(e, e[1:])
    ]
    out.append(
        {
            "label": f"{_num(e[-1])} m and more",
            "phrase": f"{_num(e[-1])} m {adj} or more",
            "slug": f"{e[-1]:g}-m-{adj}-or-more",
        }
    )
    out.append(
        {
            "label": "Not recorded",
            "phrase": f"of unrecorded {noun}",
            "slug": f"{noun}-not-recorded",
            "crumb": f"{noun.capitalize()} not recorded",
        }
    )
    for b in out:
        b.setdefault("crumb", b["phrase"][0].upper() + b["phrase"][1:])
    return out


def _reserved(slug: str) -> bool:
    return slug in RESERVED or slug.startswith(RESERVED_PREFIXES) or bool(re.search(r"-page-\d+$", slug))


class Vocab:
    """The words pages show, all from the ontology and the attribute registry."""

    def __init__(self) -> None:
        self.status = config.ontology("site_status")
        self.status_label = {k: v["label"] for k, v in self.status["terms"].items()}
        self.disused = self.status["group"]["label"]
        self.disused_members = [self.status_label[k] for k in schema.STATUS if k in schema.LEGACY_STATUS]
        self.commodity = config.ontology("commodity")["terms"]
        groups = config.ontology("commodity_group")["terms"]
        self.group_order = sorted(groups, key=lambda g: (groups[g]["order"], g))
        self.group_label = {g: groups[g]["label"] for g in groups}
        wt, realm = config.ontology("working_type")["terms"], config.ontology("working_realm")["terms"]
        self._working_terms = wt
        self.working = {k: (wt.get(k) or realm.get(k) or {}).get("label") for k in schema.WORKING_TYPE}
        reg = attributes.registry()
        self.attr = {a["id"]: a for a in attributes.attributes("site", "gold")}
        self.how = reg["provenance_labels"]
        self.depth = explore.depth_bands()
        self._vocabs: dict[str, dict] = {}
        fv = config.ontology("working_facet")
        self.measures = {k: {**m, "bands": _bands(m)} for k, m in fv["measures"].items()}
        self.facets = {
            k: {"code": k, **t} for k, t in fv["terms"].items()
        }  # in vocabulary order: the order of the chips
        self.facet_of_type = {m: k for k, t in fv["terms"].items() for m in t["members"]}

    def term(self, vocabulary: str | None, code: object) -> str:
        """A vocabulary's label for a code, or the publisher's own word in sentence case when there is no such term."""
        terms = self._terms(vocabulary) if vocabulary else {}
        t = terms.get(str(code))
        return (t.get("label") or t.get("name")) if t else _sentence(code)

    def _terms(self, vocabulary: str) -> dict:
        if vocabulary not in self._vocabs:
            path = config.CATALOG / "ontology" / f"{vocabulary}.yaml"
            self._vocabs[vocabulary] = (config.ontology(vocabulary).get("terms") or {}) if path.exists() else {}
            self._vocabs[vocabulary] = {str(k): v for k, v in self._vocabs[vocabulary].items()}
        return self._vocabs[vocabulary]

    def working_label(self, feature_type: str) -> str | None:
        term = self._working_terms.get(feature_type)
        return term["label"] if term else None

    def label(self, attr: str) -> str:
        return self.attr[attr]["label"]

    def depth_band(self, d: float | None) -> int:
        return len(self.depth["edges"]) + 1 if d is None else bisect.bisect_right(self.depth["edges"], d)

    def facet_band(self, measure: str, v: float | None) -> int:
        """The band of a facet's measured value; the last band is "not recorded"."""
        edges = self.measures[measure]["edges"]
        return len(edges) + 1 if v is None else bisect.bisect_right(edges, v)


def _measure(v: float | None, note: str | None, how: str | None, vocab: Vocab, unit: str = "m") -> str | None:
    if v is None:
        return None
    q = vocab.attr["depth_m"]["note_labels"].get(note or "", "")
    out = f"{q + ' ' if q else ''}{_num(v)} {unit}"
    if how in vocab.how and how != "source":
        out += f" ({vocab.how[how]})"
    return out


# ---- site detail (L3b milestone 2): every registry attribute and every related view row of a site --------------------

VIEW_NAMES = (
    "activities",
    "measures",
    "documents",
    "parties",
    "workings_summary",
    "texts",
    "orientations",
    "tenures",
    "doubtful",
)
# A value a check flagged is never shown as a fact: always in these words (from the `doubtful` view; check id -> its name).
DOUBTFUL = "recorded as {value}, doubtful: it fails the {check} check"
# Registry attributes shown by the Facts table, the prose or the Description section already; each still has its place.
SHOWN_IN_FACTS = (
    "name",
    "alt_names",
    "status",
    "working_type",
    "commodity_codes",
    "position",
    "discovery_year",
    "has_production",
    "depth_m",
    "length_m",
    "width_m",
    "admin1",
    "description",
)
# Attributes a page states through another one, never on their own: the region names the country; the status names the
# disused group (and its retired word is not shown, D80); the primary commodity code is the commodity named first.
NOT_SHOWN = {"country": "admin1", "is_legacy": "status", "primary_commodity_code": "commodity_codes"}
# The groups of the detail, in page order: (key, heading, the registry attributes placed in it).
DETAIL_GROUPS = (
    (
        "geology",
        "Geology",
        (
            "host_lithology",
            "host_units",
            "host_ages",
            "deposit_model",
            "deposit_model_detail",
            "mineralisation_age",
            "ore_minerals",
            "ore_observations",
            "deposit_form",
            "deposit_expression",
            "alteration",
        ),
    ),
    (
        "production",
        "Production and activity",
        ("first_worked_year", "last_worked_year", "main_commodity_size", "exploration_status"),
    ),
    ("resources", "Resources and reserves", ("has_resource",)),
    ("workings-stated", "Workings in the records", ("working_types", "working_realms")),
    ("history", "History and description", ()),
    ("documents", "Documents and reports", ("document_count",)),
    ("tenure", "Tenure", ()),
    ("companies", "Companies", ()),
    (
        "record",
        "Record",
        (
            "site_kind",
            "era",
            "size_class",
            "size_basis",
            "commodity_size_classes",
            "primary_commodity",
            "commodity_symbols",
            "commodity_groups",
            "exposure_type",
            "site_groups",
            "locality",
            "location_method",
            "field_checked",
            "record_created",
            "record_updated",
            "in_current_release",
            "web_links",
        ),
    ),
    ("other", "Other recorded facts", ()),
)
# The explorer's site view renders the views from this table (written to data/pages/detail.json): view -> (group, heading,
# [(column, heading, vocabulary)]). The static page builds the same groups in Atlas.detail.
VIEW_TABLES = {
    "orientations": (
        "geology",
        "Orientation",
        [("structure", "Structure", None), ("measure", "Measure", None), ("degrees", "Degrees", None)],
    ),
    "activities": (
        "production",
        "Production and activity periods",
        [
            ("activity_type", "Activity", "activity_type"),
            ("period_type", "Period", "period_type"),
            ("t_from", "From", None),
            ("t_to", "To", None),
            ("commodity", "Commodity", "commodity"),
            ("product_form", "Form", "product_form"),
            ("amount", "Amount", None),
            ("unit", "Unit", None),
            ("ore_amount_t", "Ore (t)", None),
            ("recovered_grade", "Grade", None),
            ("grade_unit", "Grade unit", None),
            ("summary_of", "Publisher's total of", None),
        ],
    ),
    "measures": (
        "resources",
        "Estimates",
        [
            ("category", "Category", "measure_category"),
            ("reporting_code", "Reporting code", "reporting_code"),
            ("as_at_year", "As at", None),
            ("ore_tonnage_t", "Ore (t)", None),
            ("commodity", "Commodity", "commodity"),
            ("amount", "Amount", None),
            ("unit", "Unit", None),
            ("grade", "Grade", None),
            ("grade_unit", "Grade unit", None),
        ],
    ),
    "workings_summary": (
        "workings-stated",
        "Workings by type",
        [
            ("working_type", "Working", "working_type"),
            ("realm", "Realm", "working_realm"),
            ("stated_presence", "Stated", "working_presence"),
            ("stated_count", "Stated count", None),
            ("positioned_count", "Positioned, by reference", None),
            ("positioned_count_nearest", "Positioned, nearest site", None),
            ("min_depth_m", "Shallowest (m)", None),
            ("max_depth_m", "Deepest (m)", None),
        ],
    ),
    "texts": ("history", "Texts", [("text_kind", "Kind", "text_kind"), ("text", "Text", None)]),
    "documents": (
        "documents",
        "Documents",
        [
            ("native_ref", "Reference", None),
            ("document_type", "Type", "document_type"),
            ("title", "Title", None),
            ("year", "Year", None),
            ("authors", "Authors", None),
            ("citation_source", "Published in", None),
        ],
    ),
    "tenures": (
        "tenure",
        "Titles",
        [
            ("tenure_type", "Type", "tenure_type"),
            ("number", "Number", None),
            ("historic", "Historic", None),
            ("valid_from", "From", None),
            ("valid_to", "To", None),
        ],
    ),
    "parties": (
        "companies",
        "Companies",
        [
            ("name", "Company", None),
            ("role", "Role", "party_role"),
            ("valid_from", "From", None),
            ("valid_to", "To", None),
        ],
    ),
}


def _sentence(word: str) -> str:
    """A publisher's own word as shown: each all-capitals word of two or more letters in title case ("MOUNT WARNER
    VOLCANICS/Q" -> "Mount Warner Volcanics/Q", "GOLD (NATIVE)" -> "Gold (Native)"); any other word keeps the
    publisher's capitalisation. A bare code's underscores become spaces ("OPEN_CUT" -> "Open Cut")."""
    w = str(word).strip()
    if "_" in w and " " not in w:
        w = w.replace("_", " ")
    return re.sub(r"[A-Za-z]{2,}", lambda m: m.group(0).capitalize() if m.group(0).isupper() else m.group(0), w)


def _iso(d) -> str:
    return d.isoformat() if isinstance(d, date) else (str(d) if d is not None else "")


def _year(d) -> str:
    return str(d.year) if isinstance(d, date) else (str(d) if d is not None else "")


def view_files(gold: pathlib.Path) -> dict[str, list[str]]:
    """The committed view files, relative to gold, by view (HTTP readers cannot glob, so the explorer reads this list)."""
    root = gold / "views"
    return {
        v: sorted(str(p.relative_to(gold)) for p in (root / v).glob("*/*.parquet"))
        for v in VIEW_NAMES
        if (root / v).is_dir()
    }


def load_views(gold: pathlib.Path, ids: list[str]) -> dict[str, dict[str, list[dict]]]:
    """Every view row of the given sites: ``view -> ama_id -> rows`` in a fixed order (all columns ascending)."""
    con = duckdb.connect()
    con.register("want", pa.table({"ama_id": pa.array(sorted(ids), pa.string())}))
    out: dict[str, dict[str, list[dict]]] = {}
    for v, files in view_files(gold).items():
        rel = con.sql(
            f"SELECT v.* FROM read_parquet({[str(gold / f) for f in files]!r}, union_by_name=true) v JOIN want USING (ama_id) ORDER BY ALL"
        )
        names = rel.columns
        rows: dict[str, list[dict]] = defaultdict(list)
        for row in rel.fetchall():
            r = dict(zip(names, row))
            rows[r["ama_id"]].append(r)
        out[v] = rows
    return out


def load_detail(gold: pathlib.Path, ids: list[str], attrs: list[dict]) -> dict[str, dict]:
    """The registry columns of the given sites that the base load leaves out, with their companions."""
    index = json.loads((gold / "index.json").read_text())
    files = [str(gold / e["path"]) for e in index["sites"]]
    con = duckdb.connect()
    have = set(con.sql(f"SELECT * FROM read_parquet({files!r}) LIMIT 0").columns)
    cols = [
        c
        for a in attrs
        for c in (a["id"], *(a["id"] + k for k in ("__provenance", "__confidence", "__member", "__note")))
        if c in have
    ]
    con.register("want", pa.table({"ama_id": pa.array(sorted(ids), pa.string())}))
    rel = con.sql(f"SELECT ama_id, {', '.join(cols)} FROM read_parquet({files!r}) JOIN want USING (ama_id)")
    names = rel.columns
    return {row[0]: dict(zip(names, row)) for row in rel.fetchall()}


FACT_COLS = (
    "name",
    "status",
    "working_type",
    "commodity_codes",
    "position",
    "discovery_year",
    "has_production",
    "depth_m",
    "length_m",
    "width_m",
    "admin1",
)


def load(gold: pathlib.Path) -> list[dict]:
    """Every gold site, in id order, with the columns pages use."""
    index = json.loads((gold / "index.json").read_text())
    files = [str(gold / e["path"]) for e in index["sites"]]
    comp = ", ".join(f"{c}__provenance, {c}__confidence, {c}__member" for c in FACT_COLS)
    cols = (
        "ama_id, name, alt_names, status, working_type, commodity_codes, primary_commodity_code, commodity_symbols, primary_commodity, lon, lat, coord_accuracy_m, "
        "discovery_year, has_production, depth_m, length_m, width_m, description, admin1, sources, "
        f"depth_m__note, length_m__note, width_m__note, {comp}"
    )
    rel = duckdb.connect().sql(f"SELECT {cols} FROM read_parquet({files!r}) WHERE country IS NOT NULL ORDER BY ama_id")
    names = [d[0] for d in rel.description]
    return [dict(zip(names, row)) for row in rel.fetchall()]


def load_workings(gold: pathlib.Path) -> dict[str, list[tuple]]:
    """Counts by type with depth ranges of the workings linked to each site: aggregates only, never a position
    (SPEC-PERMALINKS section 4). ``ama_id -> [(type, count, shallowest, deepest)]`` in type order."""
    index = json.loads((gold / "index.json").read_text())
    files = [str(gold / f["path"]) for f in index.get("features", [])]
    if not files:
        return {}
    rel = duckdb.connect().sql(
        "SELECT ama_id, feature_type, count(*), min(coalesce(depth_min_m, depth_m)), max(coalesce(depth_max_m, depth_m)) "
        f"FROM read_parquet({files!r}) WHERE ama_id IS NOT NULL AND feature_type IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2"
    )
    out: dict[str, list[tuple]] = defaultdict(list)
    for ama_id, ftype, n, lo, hi in rel.fetchall():
        out[ama_id].append((ftype, n, lo, hi))
    return out


def load_working_kinds(gold: pathlib.Path) -> dict[str, dict[str, float | None]]:
    """The kinds of working each site has, from gold's workings_summary view (the table a site page shows as "Workings by
    type"): a row stated present, or with a positioned opening linked to the site. A row stated absent with nothing
    positioned is left out. ``ama_id -> {working_type: deepest recorded (m) or None}``."""
    files = view_files(gold).get("workings_summary", [])
    if not files:
        return {}
    rel = duckdb.connect().sql(
        "SELECT ama_id, working_type, max(max_depth_m) FROM read_parquet("
        + repr([str(gold / f) for f in files])
        + ", union_by_name=true) "
        "WHERE stated_presence = 'PRESENT' OR coalesce(positioned_count, 0) > 0 OR coalesce(positioned_count_nearest, 0) > 0 "
        "GROUP BY 1, 2 ORDER BY 1, 2"
    )
    out: dict[str, dict[str, float | None]] = defaultdict(dict)
    for ama_id, wt, deepest in rel.fetchall():
        out[ama_id][wt] = deepest
    return out


def _products() -> dict[str, dict]:
    """Every product of the catalogue (catalog/products/<cc>.yaml) with its title and the dates of its tables (the
    publisher's modified date where the product manifest records one, else the fetch date)."""
    out: dict[str, dict] = {}
    for path in sorted((config.CATALOG / "products").glob("*.yaml")):
        for pid, prod in (yaml.safe_load(path.read_text()) or {}).items():
            if pid.startswith("_") or not isinstance(prod, dict):
                continue
            man = config.MANIFESTS / "products" / f"{pid}.json"
            tables = json.loads(man.read_text()).get("tables", {}) if man.exists() else {}
            dates = {}
            for tid, tm in sorted(tables.items()):
                if (tm or {}).get("modified"):
                    dates[str(tid).lower()] = f"edition {str(tm['modified'])[:10]}"
                elif (tm or {}).get("fetched"):
                    dates[str(tid).lower()] = f"fetched {str(tm['fetched'])[:10]}"
            fetched = sorted(str(tm.get("fetched"))[:10] for tm in tables.values() if (tm or {}).get("fetched"))
            out[pid] = {
                "title": prod.get("title") or "",
                "dates": dates,
                "licence": prod.get("licence") or "",
                "licence_url": prod.get("licence_url") or "",
                "attribution": prod.get("attribution") or "",
                "url": prod.get("url") or "",
                "retrieved": fetched[-1] if fetched else "",
                "redistribute": bool(prod.get("redistribute")),
            }
    return out


class Atlas:
    """Everything the pages need, computed once from gold."""

    def __init__(self, gold: pathlib.Path, base: str, host: str) -> None:
        self.base, self.host = base, host
        self.vocab = v = Vocab()
        index = json.loads((gold / "index.json").read_text())
        reg = json.loads((gold / index["regions"]).read_text())
        self.regions = {
            r["code"]: {"code": r["code"], "name": r["name"], "slug": _slug(r["name"])} for r in reg["regions"]
        }
        self.sources = json.loads((gold / "sources.json").read_text())
        raw = load(gold)
        # a site from a source that does not allow redistribution has no page (SPEC-PERMALINKS section 4)
        self.withheld = sum(1 for s in raw if any(not self.sources[x]["redistribute"] for x in s["sources"] or []))
        self.sites = [s for s in raw if all(self.sources[x]["redistribute"] for x in s["sources"] or [])]
        # commodity: a raw code is an ontology term, or a term's own name; anything else has no name and is not shown
        by_name = {str(t["name"]).upper(): k for k, t in v.commodity.items()}
        fold = lambda c: c if c in v.commodity else by_name.get(c)  # noqa: E731
        for s in self.sites:
            s["id10"] = s["ama_id"][4:].lower()
            # the publisher's codes that name a term, and the model's harmonised commodities (commodity_symbols)
            raw = {fold(c) for c in (s["commodity_codes"] or []) if fold(c)} | {
                c for c in (s["commodity_symbols"] or []) if c in v.commodity
            }
            # the model's primary commodity (primary_commodity_v1) when gold has it, else the publisher's primary code
            model = s["primary_commodity"] if s["primary_commodity"] in v.commodity else None
            s["cods"] = sorted(raw | ({model} if model else set()), key=lambda c: (v.commodity[c]["name"], c))
            p = model or (fold(s["primary_commodity_code"]) if s["primary_commodity_code"] else None)
            s["prim"] = p if p in s["cods"] else (s["cods"][0] if s["cods"] else None)
            # one primary commodity for title, prose, breadcrumbs and lists (SPEC-MODEL 7.5, primary_commodity_v1):
            # the primary first, the others after it in (name, code) order
            if s["prim"]:
                s["cods"] = [s["prim"]] + [c for c in s["cods"] if c != s["prim"]]
            # one entry per commodity name after folding (a publisher code and a harmonised term can name the same commodity)
            names: set[str] = set()
            s["cods"] = [
                c for c in s["cods"] if not (v.commodity[c]["name"] in names or names.add(v.commodity[c]["name"]))
            ]
        self._index_slugs()
        self._site_slugs()
        self.workings = load_workings(gold)
        self._facet_values(load_working_kinds(gold))
        self.imagery: dict[str, dict] = {}  # ama_id -> chips and their AI reading (ama.imagery.display); set by write()
        self.kind_label = {k: v_["label"].lower() for k, v_ in config.ontology("site_kind")["terms"].items()}
        self._by_id = {s["id10"]: s for s in self.sites}
        self._grid: dict[tuple[int, int], list[dict]] = defaultdict(list)
        for s in self.sites:
            self._grid[(math.floor(s["lat"] / 0.25), math.floor(s["lon"] / 0.25))].append(s)
        self._titles()
        self._lists = self.lists()
        # every site of a redistributable source has a page (D87: rendered by the Worker from its payload); no budget
        self.published = set(self._by_id)
        self.gold = gold
        self.products = _products()
        self.edition = hashlib.sha256((gold / "index.json").read_bytes()).hexdigest()[
            :12
        ]  # as ama.pages.summary names it
        self._detail_attrs = [a for a in v.attr.values() if a["id"] not in SHOWN_IN_FACTS and a["id"] not in NOT_SHOWN]
        self._detail: dict[str, dict] = {}
        self._views: dict[str, dict[str, list[dict]]] = {}
        self._clashing: set[str] = set()  # the meta description is the renderer's now; no static page compares them
        self.canonical_lookup = {i: self._by_id[i]["slug"][: -len(i)].rstrip("-") for i in sorted(self.published)}

    # ---- slugs -------------------------------------------------------------------------------
    def _index_slugs(self) -> None:
        v = self.vocab
        counts: dict[str, int] = defaultdict(int)
        rc: dict[tuple[str, str], int] = defaultdict(int)
        for s in self.sites:
            for c in s["cods"]:
                counts[c] += 1
                if s["admin1"] in self.regions:
                    rc[(s["admin1"], c)] += 1
        used = {r["slug"] for r in self.regions.values()}
        self.commodities: dict[str, dict] = {}
        for c in sorted(counts, key=lambda c: (v.commodity[c]["name"], c)):
            if counts[c] < MIN_LIST:
                continue
            slug = _slug(v.commodity[c]["name"])
            if slug in used or _reserved(slug):
                slug += "-commodity"
            used.add(slug)
            self.commodities[c] = {
                "code": c,
                "name": v.commodity[c]["name"],
                "slug": slug,
                "n": counts[c],
                "group": v.commodity[c]["group"],
            }
        self.region_commodity = {k: n for k, n in rc.items() if n >= MIN_LIST and k[1] in self.commodities}
        for r in self.regions.values():
            if _reserved(r["slug"]):
                raise ValueError(f"region slug {r['slug']!r} is reserved")
        if len(used) != len(self.regions) + len(self.commodities):
            raise ValueError("a region slug equals a commodity slug")

    def _facet_values(self, kinds: dict[str, dict[str, float | None]]) -> None:
        """Each site's working-type facets (``working_facet.yaml``) with the value its bands read: ``s["fac"]`` is
        ``{facet: value}``, the value None for a facet with no measure or when nothing is recorded."""
        v = self.vocab
        for s in self.sites:
            linked = {f: hi for f, _n, _lo, hi in self.workings.get(s["ama_id"], [])}
            stated = kinds.get(s["ama_id"], {})
            have: dict[str, list[float]] = {}
            for wt in (*stated, *linked, *([s["working_type"]] if s["working_type"] else [])):
                f = v.facet_of_type.get(wt)
                if f is not None:
                    have.setdefault(f, []).extend(x for x in (stated.get(wt), linked.get(wt)) if x is not None)
            fac: dict[str, float | None] = {}
            for f in v.facets:  # vocabulary order
                if f not in have:
                    continue
                m = v.facets[f].get("measure")
                fac[f] = (
                    (max(have[f]) if have[f] else s["depth_m"])
                    if m == "depth"
                    else s["length_m"]
                    if m == "length"
                    else None
                )
            s["fac"] = fac

    def _site_slugs(self) -> None:
        v = self.vocab
        for s in self.sites:
            region = self.regions.get(s["admin1"], {}).get("name", "")
            feats = [v.commodity[s["prim"]]["name"] if s["prim"] else "", v.working.get(s["working_type"]) or ""]
            desc = ids.site_slug(region, s["name"] or "", [f for f in feats if f])
            s["slug"] = f"{desc}-{s['id10']}" if desc else s["id10"]

    # ---- links -------------------------------------------------------------------------------
    def explore_link(self, **q: str) -> str:
        return f"/{self.base}-explore?" + "&".join(f"{k}={v}" for k, v in q.items())

    def crumbs(self, *parts: tuple[str, str | None]) -> list[dict]:
        out = [{"name": "Atlas", "path": f"/{self.base}"}]
        out += [{"name": n, "path": f"/{self.base}-{s}" if s else None} for n, s in parts]
        return out

    # ---- site pages --------------------------------------------------------------------------
    def kind(self, s: dict) -> str:
        return self.kind_label[
            "QUARRY" if s["working_type"] == "QUARRY" else "PROSPECT" if s["status"] == "UNDEVELOPED" else "MINE"
        ]

    def _base_title(self, s: dict) -> str:
        v = self.vocab
        reg = self.regions.get(s["admin1"])
        status = "" if s["status"] in ("UNKNOWN", "OTHER") else v.status_label[s["status"]].lower()
        comm = v.commodity[s["prim"]]["name"].lower() if s["prim"] else ""
        what = " ".join(x for x in (status, comm, self.kind(s)) if x)
        return f"{s['name'] or 'Unnamed site'}: {what}" + (f", {reg['name']}" if reg else "")

    def _titles(self) -> None:
        """A unique title for every site: ``{Name}: {status} {commodity} {kind}, {region}``. A clash adds the next
        distinguishing fact (second commodity, working type, depth band), then the id (SPEC-APP 3a, site page content)."""
        v = self.vocab
        groups: dict[str, list[dict]] = defaultdict(list)
        for s in self.sites:
            s["title"] = self._base_title(s)
            groups[s["title"]].append(s)

        def extras(s: dict) -> list[str]:
            second = [f"also {v.commodity[c]['name'].lower()}" for c in s["cods"] if c != s["prim"]][
                :1
            ]  # a second commodity, never read as the main one
            band = v.depth["labels"][v.depth_band(s["depth_m"])] if s["depth_m"] is not None else ""
            return [x for x in (*second, (v.working.get(s["working_type"]) or "").lower(), band) if x]

        for group in (g for g in groups.values() if len(g) > 1):
            for step in range(1, 4):
                counts = defaultdict(int)
                for s in group:
                    s["title"] = (
                        f"{self._base_title(s)} ({', '.join(extras(s)[:step])})" if extras(s) else self._base_title(s)
                    )
                    counts[s["title"]] += 1
                if max(counts.values()) == 1:
                    break
            for s in group:
                if counts[s["title"]] > 1:
                    s["title"] = f"{s['title']} [{s['id10']}]"

    def _nearby(self, s: dict) -> list[dict]:
        """The eight nearest other sites within 25 km (a grid of 0.25 degree cells; ties by id)."""
        grid = self._grid
        cos = math.cos(math.radians(s["lat"]))
        reach_lat = 1 + int(NEARBY_KM / 111.2 / 0.25)
        reach_lon = 1 + int(NEARBY_KM / (111.2 * max(cos, 0.2)) / 0.25)
        ci, cj = math.floor(s["lat"] / 0.25), math.floor(s["lon"] / 0.25)
        found = []
        for i in range(ci - reach_lat, ci + reach_lat + 1):
            for j in range(cj - reach_lon, cj + reach_lon + 1):
                for o in grid.get((i, j), ()):
                    if o is s:
                        continue
                    d = math.hypot((o["lat"] - s["lat"]) * 111.2, (o["lon"] - s["lon"]) * 111.2 * cos)
                    if d <= NEARBY_KM:
                        found.append((d, o["id10"], o))
        return [(d, o) for d, _, o in sorted(found, key=lambda x: (x[0], x[1]))[:NEARBY_N]]

    def link(self, s: dict) -> str:
        """A site's page slug when it is published; otherwise its place in the explorer (never a dead link)."""
        return s["slug"] if s["id10"] in self.published else self.explore_link(sel=s["ama_id"])

    def is_thin(self, s: dict) -> bool:
        """Only a name and a position: no commodity, no status but Unknown, no depth, no workings (SPEC-APP 3a)."""
        return not s["cods"] and s["status"] == "UNKNOWN" and s["depth_m"] is None and s["ama_id"] not in self.workings

    @staticmethod
    def ordered(sites: list[dict]) -> list[dict]:
        return sorted(sites, key=lambda s: (not s["name"], (s["name"] or "").casefold(), s["id10"]))

    def first_page_sites(self, lst: dict) -> list[dict]:
        top = self.ordered(lst["sites"])[:PAGE_SIZE]
        return top + [s for s in self.deepest(lst["sites"], key=self.depth_key(lst)) if s not in top]

    def depth_key(self, lst: dict):
        """The depth a list's "deepest recorded" reads: a depth facet's own value on its pages, else the site's depth."""
        f = lst.get("facet")
        if f and self.vocab.facets[f].get("measure") == "depth":
            return lambda s: s["fac"][f]
        return lambda s: s["depth_m"]

    @staticmethod
    def deepest(sites: list[dict], n: int = 3, key=lambda s: s["depth_m"]) -> list[dict]:
        return sorted((s for s in sites if key(s)), key=lambda s: (-key(s), s["id10"]))[:n]

    def card(self, s: dict, dedupe: bool = True) -> dict:
        v = self.vocab
        reg = self.regions.get(s["admin1"])
        status = v.status_label.get(s["status"], s["status"])
        comms = [v.commodity[c]["name"] for c in s["cods"]]
        wt = v.working.get(s["working_type"])
        how = lambda col: v.how.get(s.get(f"{col}__provenance") or "", "not recorded")
        conf = lambda col: self._conf(s.get(f"{col}__confidence"))
        fx = lambda col, value, h=None, c=None: [
            v.label(col),
            value,
            how(col) if h is None else h,
            conf(col) if c is None else c,
            *self.source_of_member(s.get(f"{col}__member")),
        ]
        facts: list[list[str]] = [fx("status", status)]
        if wt:
            facts.append(fx("working_type", wt))
        if comms:
            facts.append(fx("commodity_codes", ", ".join(comms)))
        acc = s["coord_accuracy_m"]
        facts.append(
            fx("position", f"{s['lat']:.5f}, {s['lon']:.5f}" + (f" (recorded to about {_num(acc)} m)" if acc else ""))
        )
        for col in ("depth_m", "length_m", "width_m"):
            if s[col] is not None:
                q = v.attr["depth_m"]["note_labels"].get(s[f"{col}__note"] or "", "")
                facts.append(fx(col, f"{q + ' ' if q else ''}{_num(s[col])} m"))
        if s["discovery_year"]:
            facts.append(fx("discovery_year", str(s["discovery_year"])))
        if s["has_production"] is not None:
            facts.append(fx("has_production", "Yes" if s["has_production"] else "No"))
        if s["alt_names"]:
            facts.append(fx("alt_names", "; ".join(s["alt_names"]), "", ""))
        if reg:
            facts.append(fx("admin1", reg["name"]))
        work = [
            [v.working_label(f), n, _range(lo, hi)]
            for f, n, lo, hi in self.workings.get(s["ama_id"], [])
            if v.working_label(f)
        ]
        subject = s["name"] or "Unnamed site"
        kind = self.kind(s)
        # the prose: sentence templates chosen by which fields are known; nothing is said that the data does not hold
        what = " ".join(
            x
            for x in (
                "" if s["status"] in ("UNKNOWN", "OTHER") else status.lower(),
                comms[0].lower() if comms else "",
                kind,
            )
            if x
        )
        prose = [
            f"{subject} is recorded as {'an' if what[0] in 'aeiou' else 'a'} {what}{' in ' + reg['name'] if reg else ''}."
        ]
        if len(comms) > 1:
            prose.append(f"The records name {_join([c.lower() for c in comms])} as its commodities.")
        depth = next((f for f in facts if f[0] == v.label("depth_m")), None)
        if depth:
            prose.append(
                f"Its recorded depth is {depth[1]}" + (f" ({depth[2]})." if depth[2] != "not recorded" else ".")
            )
        if work:
            prose.append(
                "Linked workings: "
                + _join(
                    [
                        f"{n} {w.lower()}{'' if n == 1 or w.endswith('s') else 's'}" + (f" ({rng})" if rng else "")
                        for w, n, rng in work[:4]
                    ]
                )
                + "."
            )
        if s["discovery_year"]:
            prose.append(
                f"It was first recorded in {s['discovery_year']}"
                + (", and production is recorded." if s["has_production"] else ".")
            )
        if len(prose) < 4 and acc:
            prose.append(f"Its position is recorded to about {_num(acc)} m.")
        prose = prose[:4]
        if len(prose) < 2:
            prose.append(f"Its recorded position is {s['lat']:.4f}, {s['lon']:.4f}.")
        detail = " ".join(
            x
            for x in (
                f"Recorded depth {depth[1]}." if depth else "",
                f"{sum(n for _, n, _ in work)} linked workings." if work else "",
                f"First recorded {s['discovery_year']}." if s["discovery_year"] else "",
            )
            if x
        )
        crumbs: list[tuple[str, str]] = []
        links = []
        for c in s["cods"]:
            cm = self.commodities.get(c)
            rc = f"{cm['slug']}-in-{reg['slug']}" if cm and reg and (reg["code"], c) in self.region_commodity else None
            links.append([v.commodity[c]["name"], cm["slug"] if cm else None, rc])
        if reg:
            crumbs.append((reg["name"], reg["slug"]))
            if s["prim"] in self.commodities and (reg["code"], s["prim"]) in self.region_commodity:
                crumbs.append(
                    (
                        f"{self.commodities[s['prim']]['name']} in {reg['name']}",
                        f"{self.commodities[s['prim']]['slug']}-in-{reg['slug']}",
                    )
                )
        elif s["prim"] in self.commodities:
            crumbs.append((self.commodities[s["prim"]]["name"], self.commodities[s["prim"]]["slug"]))
        nearby = [
            [o["name"] or "Unnamed site", self.link(o), f"{d:.1f} km", v.status_label.get(o["status"], o["status"])]
            for d, o in self._nearby(s)
        ]
        sources = sorted(s["sources"] or [])
        place = f" in {reg['name']}" if reg else ""
        desc = f"{subject}, {what}{place}. {detail} Position {s['lat']:.4f}, {s['lon']:.4f}.".replace("  ", " ")
        if dedupe and s["id10"] in self._clashing:
            desc += f" Record {s['id10']}."
        sections = self.detail(s, facts) if dedupe else []  # appends the doubtful values to the facts, after the prose
        return {
            "u": s["slug"],
            "n": subject,
            "t": s["title"],
            "d": desc,
            "id": s["id10"],
            "la": round(s["lat"], 6),
            "lo": round(s["lon"], 6),
            "r": reg["name"] if reg else None,
            "p": prose,
            "f": facts,
            "w": work,
            "k": links,
            "nb": nearby,
            "x": s["description"] or None,
            "c": [[n, sl] for n, sl in crumbs],
            "s": sources,
            "e": self.explore_link(sel=s["ama_id"]),
            "thin": self.is_thin(s),
            "g": sections,
        }

    # ---- site detail -------------------------------------------------------------------------
    @staticmethod
    def _conf(c: float | None) -> str:
        c = c or 0
        return next((w for floor, w in CONFIDENCE_BANDS if c > floor or (floor == 0 and c > 0)), "")

    def source_of_member(self, member: str | None) -> list[str]:
        """``[display name, date]`` of the source a gold value came from (its member's source; never the raw id)."""
        src = self.sources.get((member or "").split(":", 1)[0])
        return [src["title"], f"fetched {src['fetched_at'][:10]}"] if src else ["", ""]

    def source_of_row(self, source_id: str | None, record_id: str | None = None) -> list[str]:
        """``[display name, date]`` of a view row: the product its record came from (the publisher's edition date where
        the product manifest has one, else the fetch date), else the catalogue source."""
        parts = (record_id or "").split("/")
        prod = self.products.get(parts[4]) if (record_id or "").startswith("ama://record/") and len(parts) > 5 else None
        table = parts[5].lower() if prod else None
        if prod is None and source_id in self.products:
            prod = self.products[source_id]
        if prod is not None:
            dates = prod["dates"]
            return [prod["title"], dates.get(table or "") or (next(iter(dates.values())) if len(dates) == 1 else "")]
        if source_id in self.sources:
            return self.source_of_member(source_id)
        return ["", ""]

    def sources_of_row(self, source_ids: list[str] | None) -> list[str]:
        """``[display names, date]`` of a view row that several products fed (workings_summary ``source_ids``): the names
        joined by "; " in name order; the date only when there is one product."""
        found = [self.source_of_row(x) for x in sorted(set(source_ids or []))]
        found = sorted({tuple(f) for f in found if f[0]})
        if len(found) == 1:
            return list(found[0])
        return ["; ".join(dict.fromkeys(f[0] for f in found)), ""]

    def _value(self, a: dict, d: dict) -> str | None:
        """A registry attribute's value as words: a vocabulary label, else the publisher's word in sentence case."""
        val = d.get(a["id"])
        if val is None or (isinstance(val, list) and not val) or val == a.get("unknown_value"):
            return None
        v, typ, voc = self.vocab, a["type"], a.get("vocabulary")
        if typ == "term":
            return v.term(voc, val)
        if typ == "terms":
            if a["id"] == "commodity_size_classes":
                pairs = [str(x).split("=", 1) for x in val]
                return (
                    "; ".join(
                        f"{v.term('commodity', c)}: {v.term(voc, k)}" if k else v.term("commodity", c)
                        for c, k in ((p[0], p[1] if len(p) > 1 else "") for p in pairs)
                    )
                    or None
                )
            return "; ".join(v.term(voc, x) for x in val if x != a.get("unknown_value")) or None
        if typ == "texts":
            return "; ".join(str(x) for x in val)
        if typ == "flag":
            return "Yes" if val else "No"
        if typ in ("year", "count"):
            return str(val)
        if typ == "number":
            q = v.attr["depth_m"]["note_labels"].get(d.get(f"{a['id']}__note") or "", "")
            return f"{q + ' ' if q else ''}{_num(val)}" + (f" {a['unit']}" if a.get("unit") else "")
        return str(val)  # free text, as the publisher wrote it

    def _row(self, a: dict, d: dict) -> list[str] | None:
        val = self._value(a, d)
        if val is None:
            return None
        col = a["id"]
        return [
            a["label"],
            val,
            self.vocab.how.get(d.get(f"{col}__provenance") or "", "not recorded"),
            self._conf(d.get(f"{col}__confidence")),
            *self.source_of_member(d.get(f"{col}__member")),
        ]

    def site_extra(self, s: dict) -> tuple[dict, dict[str, list[dict]]]:
        """A site's other registry columns and its view rows (loaded at start for published sites, on demand for others)."""
        a = s["ama_id"]
        if a not in self._detail:
            self._detail.update(load_detail(self.gold, [a], self._detail_attrs) or {a: {}})
            for k, rows in load_views(self.gold, [a]).items():
                self._views.setdefault(k, defaultdict(list)).update(rows)
        return self._detail.get(a) or {}, {k: list(self._views.get(k, {}).get(a, [])) for k in VIEW_NAMES}

    def detail(self, s: dict, facts: list[list[str]]) -> list[dict]:
        """Every registry attribute the facts do not show and every view row of the site, grouped into sections:
        ``{"id", "h" heading, "f" rows [label, value, how, confidence, source, date], "t" tables {"id", "h", "c" columns,
        "r" rows [cells..., source, date]}, "x" texts [kind, text, source, date, doubtful note], "n" notes}``. Nothing a
        site has is dropped: an attribute no group places goes to "Other recorded facts". Doubtful values join ``facts``."""
        v = self.vocab
        d, views = self.site_extra(s)
        g = {k: {"id": k, "h": h, "f": [], "t": [], "x": [], "n": []} for k, h, _ in DETAIL_GROUPS}
        placed: set[str] = set()
        for k, _, attrs in DETAIL_GROUPS:
            for aid in attrs:
                placed.add(aid)
                if aid in v.attr and (r := self._row(v.attr[aid], d)):
                    g[k]["f"].append(r)
        for a in self._detail_attrs:
            if a["id"] not in placed and (r := self._row(a, d)):
                g["other"]["f"].append(r)
        src = self.source_of_row
        comm = lambda c: v.term("commodity", str(c).split(":", 1)[-1]) if c else ""
        unit = lambda u: (u or "").strip("[]")
        amount = lambda x, u: f"{_num(x)} {unit(u)}".strip() if x is not None else ""

        # geology: orientations
        if views["orientations"]:
            g["geology"]["t"].append(
                {
                    "id": "orientation",
                    "h": "Orientation",
                    "c": ["Structure", "Measure", "Degrees"],
                    "r": [
                        [
                            _sentence(r["structure"] or ""),
                            _sentence(r["measure"] or ""),
                            f"{_num(r['degrees'])}°",
                            *src(r["source_id"]),
                        ]
                        for r in views["orientations"]
                    ],
                }
            )
        # production and activity (production_total_v1: summable periods only; publisher totals shown apart, never added)
        summable = {k for k, t_ in v._terms("period_type").items() if t_.get("summable")}
        when = lambda r: (
            r["t_from"] is None and r["t_to"] is None,
            r["t_from"] or r["t_to"] or date.min,
            r["activity_id"],
            r["commodity"] or "",
        )

        def period(r: dict) -> str:
            f, to = _year(r["t_from"]), _year(r["t_to"])
            if not f and not to:
                return v.term("period_type", r["period_type"]) if r["period_type"] else "Undated"
            return f if f == to or not to else (f"to {to}" if not f else f"{f} to {to}")

        acts = sorted(views["activities"], key=when)
        prod = [r for r in acts if r["activity_type"] == "PRODUCTION" and not r["summary_of"]]
        totals: dict[tuple, list] = {}
        ore: dict[str, tuple] = {}
        for r in prod:
            if r["period_type"] not in summable:
                continue
            if r["commodity"] and r["amount"] is not None:
                e = totals.setdefault(
                    (r["commodity"], r["product_form"] or "", r["unit"] or ""),
                    [0.0, 0, [], src(r["source_id"], r["record_id"])],
                )
                e[0] += r["amount"]
                e[1] += 1
                e[2] += [y for y in (_year(r["t_from"]), _year(r["t_to"])) if y]
            if r["ore_amount_t"] is not None:
                ore[r["activity_id"]] = (
                    r["ore_amount_t"],
                    [y for y in (_year(r["t_from"]), _year(r["t_to"])) if y],
                    src(r["source_id"], r["record_id"]),
                )
        years = lambda ys: (min(ys) if min(ys) == max(ys) else f"{min(ys)} to {max(ys)}") if ys else ""
        rows = [
            [comm(c), v.term("product_form", f) if f else "", amount(e[0], u), str(e[1]), years(e[2]), *e[3]]
            for (c, f, u), e in sorted(totals.items(), key=lambda kv: (comm(kv[0][0]), kv[0][1], kv[0][2]))
        ]
        if ore:
            ys = [y for o in ore.values() for y in o[1]]
            rows.append(
                [
                    "Ore",
                    "",
                    amount(sum(o[0] for o in ore.values()), "t"),
                    str(len(ore)),
                    years(ys),
                    *next(iter(ore.values()))[2],
                ]
            )
        if rows:
            g["production"]["t"].append(
                {
                    "id": "production_total",
                    "h": "Production totals",
                    "c": ["Commodity", "Form", "Total", "Periods added", "Years"],
                    "r": rows,
                }
            )
            g["production"]["n"].append(
                "Totals add the recorded periods of each commodity, form and unit; the publisher's own totals are listed apart and never added."
            )
        summ = [r for r in acts if r["activity_type"] == "PRODUCTION" and r["summary_of"]]
        if summ:
            g["production"]["t"].append(
                {
                    "id": "publisher_total",
                    "h": "The publisher's totals",
                    "c": ["Commodity", "Form", "Amount", "Ore"],
                    "r": [
                        [
                            comm(r["commodity"]),
                            v.term("product_form", r["product_form"]) if r["product_form"] else "",
                            amount(r["amount"], r["unit"]),
                            amount(r["ore_amount_t"], "t"),
                            *src(r["source_id"], r["record_id"]),
                        ]
                        for r in summ
                    ],
                }
            )
        if prod:
            g["production"]["t"].append(
                {
                    "id": "production",
                    "h": "Production by period",
                    "c": ["Period", "Commodity", "Form", "Amount", "Ore", "Grade"],
                    "r": [
                        [
                            period(r),
                            comm(r["commodity"]),
                            v.term("product_form", r["product_form"]) if r["product_form"] else "",
                            amount(r["amount"], r["unit"]),
                            amount(r["ore_amount_t"], "t"),
                            amount(r["recovered_grade"], r["grade_unit"]),
                            *src(r["source_id"], r["record_id"]),
                        ]
                        for r in prod
                    ],
                }
            )
        other = [r for r in acts if r["activity_type"] != "PRODUCTION"]
        if other:
            g["production"]["t"].append(
                {
                    "id": "periods",
                    "h": "Mining and exploration periods",
                    "c": ["Activity", "Period"],
                    "r": [
                        [v.term("activity_type", r["activity_type"]), period(r), *src(r["source_id"], r["record_id"])]
                        for r in other
                    ],
                }
            )
        # resources and reserves
        if views["measures"]:
            ms = sorted(
                views["measures"], key=lambda r: (-(r["as_at_year"] or 0), r["measure_id"], r["commodity"] or "")
            )
            g["resources"]["t"].append(
                {
                    "id": "measures",
                    "h": "Estimates",
                    "c": ["Category", "Reporting code", "As at", "Ore", "Commodity", "Amount", "Grade"],
                    "r": [
                        [
                            v.term("measure_category", r["category"]) if r["category"] else "",
                            v.term("reporting_code", r["reporting_code"]) if r["reporting_code"] else "",
                            str(r["as_at_year"] or ""),
                            amount(r["ore_tonnage_t"], "t"),
                            comm(r["commodity"]),
                            amount(r["amount"], r["unit"]),
                            amount(r["grade"], r["grade_unit"]),
                            *src(r["source_id"], r["record_id"]),
                        ]
                        for r in ms
                    ],
                }
            )
        # workings the sources state (working_presence, working_count) and those positioned by linked features
        # Positioned: openings with a recorded position that gold links to the site, by the source's own reference or as the
        # nearest site within gold.FEATURE_LINK_M; both count. A column empty in every row is dropped by the payload.
        if views["workings_summary"]:
            ws = views["workings_summary"]
            positioned = lambda r: (r["positioned_count"] or 0) + (r.get("positioned_count_nearest") or 0)  # noqa: E731
            stated = lambda r: (
                v.term("working_presence", r["stated_presence"])
                if r["stated_presence"] and r["stated_presence"] != "UNKNOWN"
                else ""
            )  # noqa: E731
            any_pos = any(positioned(r) for r in ws)
            g["workings-stated"]["t"].append(
                {
                    "id": "workings_summary",
                    "h": "Workings by type",
                    "c": ["Working", "Realm", "Stated", "Stated count", "Positioned", "Depth"],
                    "r": [
                        [
                            v.term("working_type", r["working_type"]),
                            v.term("working_realm", r["realm"]) if r["realm"] else "",
                            stated(r),
                            "" if r["stated_count"] is None else str(r["stated_count"]),
                            f"{positioned(r):,}" if any_pos else "",
                            _range(r["min_depth_m"], r["max_depth_m"]),
                            *self.sources_of_row(r.get("source_ids")),
                        ]
                        for r in ws
                    ],
                }
            )
            nearest = sum(r.get("positioned_count_nearest") or 0 for r in ws)
            if any_pos:
                g["workings-stated"]["n"].append(
                    f"Positioned counts the recorded openings with a position linked to this site: by the source's own reference, or as "
                    f"the nearest site within {FEATURE_LINK_M:,.0f} m"
                    + (f" ({nearest:,} of them)." if nearest else ".")
                )
            else:
                g["workings-stated"]["n"].append(
                    "No opening with a recorded position is linked to this site; the workings are known from the records only."
                )
            depth = next((f for f in facts if f[0] == v.label("depth_m") and len(f) <= 6), None)
            if depth and not any(r["min_depth_m"] is not None for r in ws):
                g["workings-stated"]["n"].append(
                    f"The depth of each kind of working is not recorded; the site's recorded depth is {depth[1]} (see Facts)."
                )
        # doubtful values: in the facts, in the doubtful words, never as a fact
        doubt: dict[tuple, list] = {}
        for r in views["doubtful"]:
            doubt.setdefault((r["attribute"], r["value"], r["unit"] or "", r["check_id"]), []).append(
                (src(r["source_id"], r["record_id"]), r["record_id"])
            )
        notes: list[tuple] = []
        for (attr, val, u, check), hits in sorted(
            doubt.items(), key=lambda kv: (kv[0][0], kv[0][1] or 0, kv[0][2], kv[0][3])
        ):
            words = DOUBTFUL.format(value=amount(val, u), check=re.sub(r"_v\d+$", "", check).replace("_", " "))
            label = v.attr[attr]["label"] if attr in v.attr else _sentence(attr.replace("_", " "))
            names = list(dict.fromkeys(h[0][0] for h in hits if h[0][0]))
            dates = list(dict.fromkeys(h[0][1] for h in hits if h[0][1]))
            facts.append(
                [label, words, v.how["source"], self._conf(0.2), "; ".join(names), "; ".join(dates), amount(val, u)]
            )  # 7th: the doubtful value
            n = int(val) if val is not None and float(val).is_integer() else None
            pat = re.compile(rf"(?<![\d.,])({n}|{n:,})(?![\d,])") if n is not None else None
            notes.append((f"{label} {words}.", {h[1] for h in hits}, pat))
        # history and description: the narrative texts by text kind, in the vocabulary's order
        order = {k: i for i, k in enumerate(v._terms("text_kind"))}
        for r in sorted(
            views["texts"],
            key=lambda r: (
                order.get(r["text_kind"], len(order)),
                r["text_kind"] or "",
                r["record_id"] or "",
                r["text"],
            ),
        ):
            note = " ".join(w for w, recs, pat in notes if r["record_id"] in recs or (pat and pat.search(r["text"])))
            g["history"]["x"].append(
                [
                    v.term("text_kind", r["text_kind"]) if r["text_kind"] else "Text",
                    r["text"],
                    *src(r["source_id"], r["record_id"]),
                    note,
                ]
            )
        # documents and reports: citations and report numbers, never files
        if views["documents"]:
            docs = list(
                {
                    r["document_id"]: r
                    for r in sorted(views["documents"], key=lambda r: (r["document_id"], r["role"] or ""), reverse=True)
                }.values()
            )
            docs = sorted(
                docs,
                key=lambda r: (
                    r["year"] is None,
                    -(r["year"] or 0),
                    r["system"] or "",
                    r["native_ref"] or "",
                    r["document_id"],
                ),
            )
            g["documents"]["t"].append(
                {
                    "id": "documents",
                    "h": "Documents",
                    "c": ["Reference", "Type", "Title", "Year", "Authors", "Published in"],
                    "r": [
                        [
                            r["native_ref"] or "",
                            v.term("document_type", r["document_type"]) if r["document_type"] else "",
                            r["title"] or "",
                            str(r["year"] or ""),
                            r["authors"] or "",
                            r["citation_source"] or "",
                            *src(r.get("source_id"), r.get("record_id")),
                        ]
                        for r in docs
                    ],
                }
            )
        # tenure (historic_tenure_ref and current titles)
        if views["tenures"]:
            g["tenure"]["t"].append(
                {
                    "id": "tenures",
                    "h": "Titles",
                    "c": ["Type", "Number", "Held", "From", "To"],
                    "r": [
                        [
                            v.term("tenure_type", r["tenure_type"]) if r["tenure_type"] else "",
                            r["number"] or "",
                            "" if r["historic"] is None else ("historic" if r["historic"] else "current"),
                            _iso(r["valid_from"]),
                            _iso(r["valid_to"]),
                            *src(r["source_id"]),
                        ]
                        for r in views["tenures"]
                    ],
                }
            )
        # companies: a named party only (a person's name is withheld in the view and never inferred here)
        named = [r for r in views["parties"] if r["name"]]
        if named:
            g["companies"]["t"].append(
                {
                    "id": "parties",
                    "h": "Companies",
                    "c": ["Company", "Role", "From", "To"],
                    "r": [
                        [
                            r["name"],
                            v.term("party_role", r["role"]) if r["role"] else "",
                            _iso(r["valid_from"]),
                            _iso(r["valid_to"]),
                            *src(r.get("source_id"), r.get("record_id")),
                        ]
                        for r in named
                    ],
                }
            )
        unnamed = sum(1 for r in views["parties"] if not r["name"] and r["party_kind"] == "ORGANISATION")
        if unnamed:
            g["companies"]["n"].append(
                f"{unnamed:,} company record{'' if unnamed == 1 else 's'} linked to this site carr{'ies' if unnamed == 1 else 'y'} no company name in this release."
            )
        return [x for x in g.values() if x["f"] or x["t"] or x["x"] or x["n"]]

    def explorer_detail(self) -> dict:
        """What the explorer's site view needs to show the same detail: the view files, the groups, the column headings,
        the vocabulary labels, the products' titles and dates, and the doubtful wording (data/pages/detail.json)."""
        v = self.vocab
        names = sorted(
            {a["vocabulary"] for a in v.attr.values() if a.get("vocabulary")}
            | {c[2] for _, _, cols in VIEW_TABLES.values() for c in cols if c[2]}
            | {"period_type"}
        )
        labels = {
            n: {k: (t_.get("label") or t_.get("name") or k) for k, t_ in v._terms(n).items()}
            for n in names
            if v._terms(n)
        }
        summable = sorted(k for k, t_ in v._terms("period_type").items() if t_.get("summable"))
        return {
            "files": view_files(self.gold),
            "groups": [[k, h, list(a)] for k, h, a in DETAIL_GROUPS],
            "facts": list(SHOWN_IN_FACTS),
            "not_shown": sorted(NOT_SHOWN),
            "views": {k: [g, h, [list(c) for c in cols]] for k, (g, h, cols) in VIEW_TABLES.items()},
            "labels": labels,
            "summable": summable,
            "products": self.products,
            "doubtful": DOUBTFUL,
            "how": v.how,
        }

    def source_blocks(self) -> dict[str, dict]:
        """The attribution block of each source (a licence condition): the one place a source is named."""
        keep = ("title", "publisher", "licence", "licence_url", "attribution", "url")
        return {sid: {k: src[k] for k in keep} for sid, src in sorted(self.sources.items())}

    # ---- index pages -------------------------------------------------------------------------
    def row(self, s: dict, facet: str | None = None) -> list:
        """A site in a list: link, name, status, commodities; on a measured facet's page also the value its bands read."""
        v = self.vocab
        out = [
            self.link(s),
            s["name"] or "",
            v.status_label.get(s["status"], s["status"]),
            ", ".join(v.commodity[c]["name"] for c in s["cods"][:3]),
        ]
        m = v.facets[facet].get("measure") if facet else None
        if m and s["fac"][facet] is not None:
            out.append(f"{v.measures[m]['noun']} {_num(s['fac'][facet])} m")
        return out

    def counts(self, sites: list[dict]) -> dict:
        v = self.vocab
        by_status: dict[str, int] = defaultdict(int)
        by_depth = [0] * (len(v.depth["labels"]))
        for s in sites:
            by_status[s["status"]] += 1
            by_depth[v.depth_band(s["depth_m"])] += 1
        legacy = sum(n for k, n in by_status.items() if k in schema.LEGACY_STATUS)
        return {
            "status": [{"label": v.status_label[k], "n": by_status[k]} for k in schema.STATUS if by_status[k]],
            "disused": {"label": v.disused, "n": legacy},
            "depth": [{"label": v.depth["labels"][i], "n": n} for i, n in enumerate(by_depth) if n],
        }

    def lists(self) -> dict[str, dict]:
        """Every index list: slug -> its sites and the facts of the page. Landing is separate."""
        v = self.vocab
        out: dict[str, dict] = {}
        by_region: dict[str, list] = defaultdict(list)
        by_comm: dict[str, list] = defaultdict(list)
        by_rc: dict[tuple[str, str], list] = defaultdict(list)
        for s in self.sites:
            if s["admin1"] in self.regions:
                by_region[s["admin1"]].append(s)
            for c in s["cods"]:
                if c in self.commodities:
                    by_comm[c].append(s)
                    if (s["admin1"], c) in self.region_commodity:
                        by_rc[(s["admin1"], c)].append(s)
        for code in sorted(self.regions):
            r = self.regions[code]
            sites = by_region[code]
            comm_n: dict[str, int] = defaultdict(int)
            for s in sites:
                for c in s["cods"]:
                    comm_n[c] += 1
            out[r["slug"]] = {
                "kind": "region",
                "title_of": f"Mine sites in {r['name']}",
                "sites": sites,
                "crumbs": [(r["name"], None)],
                "parts": (code, None),
                "explore": self.explore_link(a1=code, leg="0"),
                "children": [
                    {
                        "label": self.commodities[c]["name"],
                        "n": n,
                        "slug": f"{self.commodities[c]['slug']}-in-{r['slug']}",
                    }
                    for c, n in sorted(
                        comm_n.items(), key=lambda kv: (-kv[1], self.commodities.get(kv[0], {}).get("name", kv[0]))
                    )
                    if (code, c) in self.region_commodity
                ],
                "children_title": "Commodities",
            }
        for c in sorted(self.commodities, key=lambda c: self.commodities[c]["slug"]):
            cm = self.commodities[c]
            sites = by_comm[c]
            rn: dict[str, int] = defaultdict(int)
            for s in sites:
                if s["admin1"] in self.regions:
                    rn[s["admin1"]] += 1
            out[cm["slug"]] = {
                "kind": "commodity",
                "title_of": f"{cm['name']} mine sites in Australia",
                "sites": sites,
                "crumbs": [(cm["name"], None)],
                "parts": (None, c),
                "explore": self.explore_link(c=c, leg="0"),
                "children": [
                    {"label": self.regions[r]["name"], "n": n, "slug": f"{cm['slug']}-in-{self.regions[r]['slug']}"}
                    for r, n in sorted(rn.items(), key=lambda kv: (-kv[1], kv[0]))
                    if (r, c) in self.region_commodity
                ],
                "children_title": "Regions",
            }
        for (r, c), sites in sorted(by_rc.items()):
            reg, cm = self.regions[r], self.commodities[c]
            out[f"{cm['slug']}-in-{reg['slug']}"] = {
                "kind": "region-commodity",
                "title_of": f"{cm['name']} mine sites in {reg['name']}",
                "sites": sites,
                "crumbs": [(reg["name"], reg["slug"]), (cm["name"], None)],
                "parts": (r, c),
                "explore": self.explore_link(a1=r, c=c, leg="0"),
                "children": [],
                "children_title": "",
            }
        self._drill_lists(out)
        return out

    def _drill_slug(self, region: str | None, commodity: str | None, tail: str) -> str:
        """``[<commodity>-]<facet>[-<band>][-in-<region>]``, in the pattern of ``<commodity>-in-<region>``."""
        parts = ([self.commodities[commodity]["slug"]] if commodity else []) + [tail]
        return "-".join(parts + ([f"in-{self.regions[region]['slug']}"] if region else []))

    def _drill_lists(self, out: dict[str, dict]) -> None:
        """The drill-down by kind of working (owner, 2026-12-16): under every region, commodity and region-by-commodity
        list, one list per working-type facet with at least MIN_LIST sites, and under a facet with a measure one list per
        band with at least MIN_LIST sites. Every list (the base ones too) gets ``drill``: the chips its page shows."""
        v = self.vocab
        made: dict[str, dict] = {}
        for slug, lst in list(out.items()):
            r, c = lst["parts"]
            by_f: dict[str, list[dict]] = defaultdict(list)
            for s in lst["sites"]:
                for f in s["fac"]:
                    by_f[f].append(s)
            types = []
            facet_lists = []
            for f, fd in v.facets.items():
                fs = by_f.get(f, [])
                if len(fs) < MIN_LIST:
                    continue
                fslug = self._drill_slug(r, c, fd["slug"])
                types.append({"code": f, "label": fd["label"], "n": len(fs), "slug": fslug})
                bands = None
                if fd.get("measure"):
                    m = v.measures[fd["measure"]]
                    by_b: dict[int, list[dict]] = defaultdict(list)
                    for s in fs:
                        by_b[v.facet_band(fd["measure"], s["fac"][f])].append(s)
                    bands = [
                        {
                            "label": b["label"],
                            "n": len(by_b[i]),
                            "slug": self._drill_slug(r, c, f"{fd['slug']}-{b['slug']}")
                            if len(by_b[i]) >= MIN_LIST
                            else None,
                        }
                        for i, b in enumerate(m["bands"])
                    ]
                facet_lists.append((fslug, f, None, fs))
                if bands:
                    facet_lists += [(bands[i]["slug"], f, i, by_b[i]) for i in range(len(bands)) if bands[i]["slug"]]
                lst.setdefault("_bands", {})[f] = bands
            lst["drill"] = {"base": {"slug": slug, "n": len(lst["sites"])}, "types": types, "facet": None, "band": None}
            for dslug, f, band, sites in facet_lists:
                fd = v.facets[f]
                bands = lst["_bands"][f]
                m = v.measures[fd["measure"]] if fd.get("measure") else None
                what = fd["label"].lower() + (f" {m['bands'][band]['phrase']}" if band is not None else "")
                fslug = self._drill_slug(r, c, fd["slug"])
                crumbs = [*lst["crumbs"][:-1], (lst["crumbs"][-1][0], slug)]
                crumbs += (
                    [(fd["label"], None)] if band is None else [(fd["label"], fslug), (m["bands"][band]["crumb"], None)]
                )
                made[dslug] = {
                    "kind": f"{lst['kind']}/working" + ("/band" if band is not None else ""),
                    "title_of": f"{self.commodities[c]['name'] + ' mine' if c else 'Mine'} sites with {what} in {self.regions[r]['name'] if r else 'Australia'}",
                    "sites": sites,
                    "crumbs": crumbs,
                    "parts": (r, c),
                    "facet": f,
                    "band": band,
                    "explore": lst["explore"],
                    "children": [],
                    "children_title": "",
                    "drill": {
                        "base": {"slug": slug, "n": len(lst["sites"])},
                        "types": types,
                        "facet": f,
                        "band": band,
                        "measure": None
                        if m is None
                        else {
                            "label": m["label"],
                            "reads": m["reads"].format(facet=fd["one"]),
                            "all": {"slug": fslug, "n": len(by_f[f])},
                            "bands": bands,
                        },
                    },
                }
            lst.pop("_bands", None)
        for dslug in made:
            if dslug in out or _reserved(dslug):
                raise ValueError(f"drill-down slug {dslug!r} clashes with another page or a reserved word")
        # links down from a facet page of a region (to its commodities) and of a commodity (to its regions)
        for dslug, d in made.items():
            r, c = d["parts"]
            if d["band"] is not None or (r and c):
                continue
            kids = []
            for o in self.commodities if r else self.regions:
                kslug = self._drill_slug(r or o, c or o, self.vocab.facets[d["facet"]]["slug"])
                if kslug in made:
                    kids.append(
                        {
                            "label": (self.commodities[o] if r else self.regions[o])["name"],
                            "n": len(made[kslug]["sites"]),
                            "slug": kslug,
                        }
                    )
            d["children"] = sorted(kids, key=lambda k: (-k["n"], k["label"]))
            d["children_title"] = "Commodities" if r else "Regions"
        out.update(made)

    def list_pages(self, slug: str, lst: dict):
        """The first page of a list: ``(key, page)`` with key ``i/<slug>`` (a static asset). It carries the counts, an intro
        paragraph written from them, links down, and the first 200 sites in name order, each linking to its site page.
        Later pages and the rest of the sites arrive with the bucket (R5b-2); until then the page says how many more there are."""
        v = self.vocab
        sites = self.ordered(lst["sites"])
        n = len(sites)
        counts = self.counts(sites)
        top_status = max(counts["status"], key=lambda s: s["n"])
        intro = [
            f"{lst['title_of']}: {n:,} recorded sites, of which {counts['disused']['n']:,} ({100 * counts['disused']['n'] // n} percent) are "
            f"{counts['disused']['label'].lower()}. The commonest status is {top_status['label'].lower()} ({top_status['n']:,})."
        ]
        if lst["children"]:
            intro.append(
                f"{lst['children_title']} with the most sites: "
                + _join([f"{c['label']} ({c['n']:,})" for c in lst["children"][:3]])
                + "."
            )
        key = self.depth_key(lst)
        deep = self.deepest(sites, key=key)
        drill = lst["drill"]
        if drill.get("measure"):
            m = drill["measure"]
            known = sum(b["n"] for b in m["bands"][:-1]) if drill["band"] is None else None
            if known is not None:
                intro.append(f"{known:,} of them have a recorded {m['label'].lower()}.")
        page = {
            "kind": lst["kind"],
            "slug": slug,
            "total": n,
            "shown": min(n, PAGE_SIZE),
            "h1": lst["title_of"],
            "title": f"{lst['title_of']}: {n:,} sites",
            "description": f"{lst['title_of']}: {n:,} recorded sites, {counts['disused']['n']:,} {counts['disused']['label'].lower()}. "
            f"From open government data; not for navigation or safety decisions.",
            "crumbs": self.crumbs(*lst["crumbs"][:-1], (lst["crumbs"][-1][0], None)),
            "explore": lst["explore"],
            "intro": intro,
            "deepest": [[s["name"] or "Unnamed site", self.link(s), f"{_num(key(s))} m"] for s in deep],
            "rows": [self.row(s, lst.get("facet")) for s in sites[:PAGE_SIZE]],
            "children": lst["children"],
            "children_title": lst["children_title"],
            "drill": drill,
            **counts,
        }
        yield f"i/{slug}", page

    # ---- landing summary and sitemaps --------------------------------------------------------
    def landing(self) -> dict:
        v = self.vocab
        regions = []
        for r in self.regions.values():
            n = sum(1 for s in self.sites if s["admin1"] == r["code"])
            regions.append({"code": r["code"], "name": r["name"], "sites": n, "slug": r["slug"]})
        groups = []
        for g in v.group_order:
            comms = [c for c in self.commodities.values() if c["group"] == g]
            if comms:
                groups.append(
                    {
                        "code": g,
                        "label": v.group_label[g],
                        "commodities": [
                            {"name": c["name"], "sites": c["n"], "slug": c["slug"]}
                            for c in sorted(comms, key=lambda c: (-c["n"], c["slug"]))
                        ],
                    }
                )
        return {
            "regions": sorted(regions, key=lambda r: (-r["sites"], r["code"])),
            "groups": groups,
            "disused": {"label": v.disused, "members": v.disused_members},
        }

    def all_pages(self):
        """Every generated page as ``(key, payload)``, in a fixed order: ``i/<slug>`` an index first page and ``s/<id>`` a
        published site page. Both are Worker static assets."""
        for slug in sorted(self._lists):
            yield from self.list_pages(slug, self._lists[slug])

    def sitemaps(self) -> dict[str, str]:
        """Canonical URLs only: one file for the landing page, the explorer and the index pages, site files by region
        (published and not thin; at most SITEMAP_MAX each), and the sitemap index naming them."""
        base, host = self.base, self.host

        def urlset(paths: list[str]) -> str:
            assert len(paths) <= SITEMAP_MAX
            return (
                '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                + "".join(f"<url><loc>{escape(f'https://{host}{p}')}</loc></url>\n" for p in paths)
                + "</urlset>\n"
            )

        files = {
            f"{base}-sitemap-pages.xml": urlset(
                [f"/{base}", f"/{base}-explore"] + [f"/{base}-{slug}" for slug in sorted(self._lists)]
            )
        }
        by_region: dict[str, list[str]] = defaultdict(list)
        for i in self.published:
            s = self._by_id[i]
            if not self.is_thin(s):
                by_region[self.regions[s["admin1"]]["slug"] if s["admin1"] in self.regions else "unplaced"].append(
                    f"/{base}-{s['slug']}"
                )
        for region in sorted(by_region):
            paths = sorted(by_region[region])
            for i in range(0, len(paths), SITEMAP_MAX):
                files[f"{base}-sitemap-sites-{region}{'' if i == 0 else f'-{i // SITEMAP_MAX + 1}'}.xml"] = urlset(
                    paths[i : i + SITEMAP_MAX]
                )
        files[f"{base}-sitemap.xml"] = (
            '<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "".join(f"<sitemap><loc>{escape(f'https://{host}/{n}')}</loc></sitemap>\n" for n in sorted(files))
            + "</sitemapindex>\n"
        )
        return files


MANIFEST_VERSION = 3
TEMPLATE_VERSION = (
    "r5b2-3"  # bump when a template's wording or the page data's shape changes: every page's hash then changes
)
CSS_NAME = "pages.css"


def page_hash(payload: object, salt: str) -> str:
    """A page's content hash: its data, the template version, the schema version and the stylesheet (``salt``)."""
    return hashlib.sha256(
        (salt + "\x1f" + json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)).encode()
    ).hexdigest()[:12]


def manifest_text(head: dict, pages: dict[str, str]) -> str:
    """One page a line, so a change is a readable diff."""
    return (
        json.dumps(head, sort_keys=True)[:-1]
        + ', "pages": {\n'
        + ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(pages.items()))
        + "\n}}\n"
    )


def diff(new: dict[str, str], old: dict[str, str]) -> dict[str, list[str]]:
    return {
        "added": sorted(set(new) - set(old)),
        "removed": sorted(set(old) - set(new)),
        "changed": sorted(k for k in new if k in old and old[k] != new[k]),
    }


def write(
    public: pathlib.Path,
    gold: pathlib.Path,
    base: str,
    assets: str,
    host: str,
    manifest: pathlib.Path,
    css: pathlib.Path,
    dry_run: bool = False,
    only_manifest: bool = False,
    imagery: dict[str, dict] | None = None,
) -> dict:
    """Generate the index first pages as static files (``<base>-<slug>.html``), the stylesheet, every site's payload in
    shards (``<assets>/data/sites/<bucket>.json`` and its ``index.json``; the Worker renders site pages from them, D87),
    the canonical-slug lookup and the sitemaps. Every index page's and every shard's content hash is recorded in
    ``manifest`` (committed); only a file whose bytes changed is written. ``dry_run`` reports against the manifest and
    writes nothing; ``only_manifest`` writes just the manifest."""
    from . import sitepayload  # imports this module

    atlas = Atlas(gold, base, host)
    atlas.imagery = imagery or {}
    stylesheet = css.read_text()
    blocks = atlas.source_blocks()
    salt = (
        f"{TEMPLATE_VERSION}\x1f{schema.SCHEMA_VERSION}\x1f{hashlib.sha256(stylesheet.encode()).hexdigest()[:12]}\x1f"
        + hashlib.sha256(json.dumps(blocks, sort_keys=True).encode()).hexdigest()[:12]
    )
    hashes = {key: page_hash(payload, salt) for key, payload in atlas.all_pages()}
    texts = {a: sitepayload.dumps(p) for a, p in sitepayload.payloads(atlas)}
    n = sitepayload.choose_n({a: len(x.encode()) for a, x in texts.items()})
    shards = sitepayload.shards(texts, n)
    del texts
    for b, text in shards.items():
        hashes[f"d/{b}"] = hashlib.sha256((salt + "\x1f" + text).encode()).hexdigest()[:12]
    sizes = sorted(len(x.encode()) for x in shards.values())
    old = json.loads(manifest.read_text())["pages"] if manifest.exists() else {}
    report = diff(hashes, old)
    thin = sum(1 for i in atlas.published if atlas.is_thin(atlas._by_id[i]))
    result = {
        "sites": len(atlas.sites),
        "withheld": atlas.withheld,
        "regions": len(atlas.regions),
        "commodities": len(atlas.commodities),
        "pages": len(hashes),
        "landing": atlas.landing(),
        "report": report,
        "index_pages": sum(1 for k in hashes if k[0] == "i"),
        "site_pages": len(atlas.published),
        "thin": thin,
        "unpublished": len(atlas.sites) - len(atlas.published),
        "buckets": n,
        "shards": len(shards),
        "shard_max": sizes[-1],
        "shard_total": sum(sizes),
        **{k: len(v) for k, v in report.items()},
        "unchanged": len(hashes) - len(report["added"]) - len(report["changed"]),
    }
    if dry_run:
        return result
    head = {"version": MANIFEST_VERSION, "template": TEMPLATE_VERSION, "schema_version": schema.SCHEMA_VERSION}
    _write(manifest, manifest_text(head, hashes))
    if only_manifest:
        return result
    ctx = pagehtml.Ctx(base, assets, host, blocks)
    _write(public / assets / CSS_NAME, stylesheet)
    _write(public / assets / "data" / "pages" / "canonical.json", _dump(atlas.canonical_lookup))
    _write(public / assets / "data" / "pages" / "detail.json", _dump(atlas.explorer_detail()))
    sites_dir = public / assets / "data" / "sites"
    want_shards = {f"{b}.json" for b in shards} | {"index.json"}
    for b, text in shards.items():
        _write(sites_dir / f"{b}.json", text)
    _write(
        sites_dir / "index.json",
        _dump({"v": sitepayload.PAYLOAD_VERSION, "n": n, "edition": atlas.edition, "sites": len(atlas.published)}),
    )
    for p in sorted(sites_dir.glob("*.json")):
        if p.name not in want_shards:
            p.unlink()
    want = set()
    for _key, payload in atlas.all_pages():
        name = f"{base}-{payload['slug']}.html"
        want.add(name)
        _write(public / name, pagehtml.render_index(ctx, payload))
    for p in sorted(public.glob(f"{base}-*.html")):
        if p.name not in want and p.name != f"{base}-explore.html":
            p.unlink()
    sitemaps = atlas.sitemaps()
    for name, text in sitemaps.items():
        _write(public / name, text)
    for p in public.glob(f"{base}-sitemap*.xml"):
        if p.name not in sitemaps:
            p.unlink()
    return result
