"""docs/SOURCE-COMPLETENESS.md, generated (SPEC-INGEST 13.2).

    python -m ama.completeness            # write the file
    python -m ama.completeness --check    # exit 1 if the committed file is stale

One row per table of every product: raw landed, staged, mapped, harmonised, in gold, explorer and
site pages, text fields tagged, tests, notes. A cell is `done`, `partial (what is missing)` or
`not started`. Inputs: the product catalogue (catalog/products/*.yaml, if present), the product, stage,
relation and ledger manifests, catalog/sources and data/manifests/<source>.json, the mapping files, and
`docs/completeness-known.yaml` for what is known by hand (tables with no manifest yet, and the cells no
manifest can fill).
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

import yaml

from . import config
from .stage import manifest_reader

HEADER = (
    "| Publisher | Table | Upstream rows | Columns | Raw landed | Staged | Mapped | Harmonised | In gold | "
    "Explorer and site pages | Text fields tagged | Tests | Notes |\n|---|---|---:|---:|---|---|---|---|---|---|---|---|---|"
)
CELLS = (
    "publisher",
    "table",
    "upstream_rows",
    "columns",
    "raw",
    "staged",
    "mapped",
    "harmonised",
    "gold",
    "explorer",
    "text",
    "tests",
    "notes",
)
DEFAULT = "not started"


def _n(v) -> str:
    return f"{v:,}" if isinstance(v, int) else str(v)


def _load_json(path: pathlib.Path) -> dict | None:
    return json.loads(path.read_text()) if path.exists() else None


class Inputs:
    """Everything the generator reads, from one repository root."""

    def __init__(self, root: pathlib.Path):
        self.root = root
        m = root / "data" / "manifests"
        self.known = yaml.safe_load((root / "docs" / "completeness-known.yaml").read_text())
        raw = {p.stem: json.loads(p.read_text()) for p in sorted((m / "products").glob("*.json"))}
        self.discovered = {
            k: v.get("discovered") or {} for k, v in raw.items()
        }  # what the publisher lists, landed or not
        self.stores = {
            k: v.get("store") for k, v in raw.items()
        }  # "local": landed in a session, objects not on the Hub
        self.products = {k: manifest_reader.adapt(v) for k, v in raw.items()}
        self.stage = {p.stem: json.loads(p.read_text()) for p in sorted((m / "stage").glob("*.json"))}
        self.ledger = {p.stem: json.loads(p.read_text()) for p in sorted((m / "ledger").glob("*.json"))}
        self.relations = {p.stem: json.loads(p.read_text()) for p in sorted((m / "relations").glob("*.json"))}
        self.catalogue: dict[str, dict] = {}
        for p in sorted((root / "catalog" / "products").glob("*.yaml")):
            self.catalogue.update(yaml.safe_load(p.read_text()) or {})
        self.sources: dict[str, dict] = {}
        for p in sorted((root / "catalog" / "sources").glob("*.yaml")):
            self.sources.update(yaml.safe_load(p.read_text()) or {})
        self.m = m

    def source_manifest(self, sid: str) -> dict | None:
        return _load_json(self.m / f"{sid}.json")

    def mapping(self, sid: str) -> dict | None:
        name = (self.sources.get(sid) or {}).get("mapping")
        p = (
            self.root / "catalog" / "mappings" / (name or f"{sid}.yaml")
        )  # a `mapping:` key names the format-1 file (config.mapping_path)
        return yaml.safe_load(p.read_text()) if p.exists() else None

    def publisher(self, product: str) -> str:
        c = self.catalogue.get(product) or {}
        return str(c.get("publisher") or c.get("title") or product)


# --------------------------------------------------------------------------------------------------
# facts about one table of a product


def table_facts(inp: Inputs, product: str, tid: str) -> dict | None:
    """Computed cells for a table of a product, or None if no manifest mentions it."""
    pm = inp.products.get(product) or {}
    sm = inp.stage.get(product) or {}
    lg = inp.ledger.get(product) or {}
    landed = (pm.get("tables") or {}).get(tid)
    staged = (sm.get("tables") or {}).get(tid)
    excluded = (pm.get("excluded") or sm.get("excluded") or {}).get(tid)
    seen = inp.discovered.get(product, {}).get(tid)
    if landed is None and staged is None and excluded is None:
        if seen is None:
            return None
        return {
            "raw": DEFAULT,
            "staged": DEFAULT,
            "tests": DEFAULT,
            "upstream_rows": seen.get("rows"),
            "notes": ["discovered at the publisher; not yet landed"],
        }
    f: dict = {}
    notes: list[str] = []
    if excluded is not None and landed is None and staged is None:
        f["raw"], f["staged"], f["tests"] = DEFAULT, DEFAULT, DEFAULT
        notes.append(f"excluded: {excluded}")
        return {**f, "notes": notes}
    if landed is not None:
        rows, pub = landed.get("rows"), landed.get("publisher_rows")
        reason = landed.get("count_mismatch_reason") or ("budget reached" if landed.get("partial") else None)
        if pub is None or rows == pub:
            f["raw"] = "done"
        else:
            f["raw"] = f"partial ({_n(rows)} of {_n(pub)} rows landed{': ' + reason if reason else ''})"
        f["upstream_rows"] = pub if pub is not None else rows
        if landed.get("fields"):
            f["columns"] = len(landed["fields"])
    elif staged is not None:
        f["raw"] = "done"  # the original file is landed and hashed; this table was read out of it
        f["upstream_rows"] = (
            staged.get("publisher_rows") if staged.get("publisher_rows") is not None else staged["rows"]
        )
    if staged is not None:
        want = (landed or {}).get("rows", staged.get("publisher_rows"))
        f["staged"] = (
            "done"
            if want is None or staged["rows"] == want
            else f"partial ({_n(staged['rows'])} of {_n(want)} rows staged)"
        )
        f.setdefault("columns", sum(1 for c in staged["columns"] if not c["name"].endswith("__raw")))
        if staged.get("misfits"):
            notes.append(
                f"{len(staged['misfits'])} column(s) hold values that do not fit their type, kept as text in `__raw`"
            )
        if staged.get("geometry"):
            notes.append(
                "geometry: "
                + "/".join(staged["geometry"].get("types") or [])
                + (
                    f" in {staged['geometry']['crs']}"
                    if staged["geometry"].get("crs")
                    else ", reference system unknown"
                )
            )
    else:
        f["staged"] = DEFAULT
    balanced = bool(lg) and not lg.get("problems") and tid in (lg.get("tables") or {})
    raw_done = f["raw"] == "done"
    if raw_done and inp.stores.get(product) == "local":
        f["raw"] = "partial (landed in a session; not yet in the evidence store)"
    if raw_done and f["staged"] == "done" and balanced:
        f["tests"] = "partial (ingest and stage contracts and the record ledger cover it; mapping tests not started)"
    elif f["raw"] == DEFAULT:
        f["tests"] = DEFAULT
    else:
        f["tests"] = "partial (ingest contract covers it; staged and ledger not yet satisfied)"
    rel = (inp.relations.get(product) or {}).get("measured") or []
    n_rel = sum(1 for r in rel if r["child"]["table"] == tid or r["parent"]["table"] == tid)
    if n_rel:
        notes.append(f"{n_rel} measured relationship(s)")
    return {**f, "notes": notes}


def find_table(inp: Inputs, product: str, name: str) -> str | None:
    """A table id of a product that is `name`, or ends with `/name` (a table inside an extracted file)."""
    ids = set((inp.products.get(product) or {}).get("tables") or {}) | set(
        (inp.stage.get(product) or {}).get("tables") or {}
    )
    ids |= set((inp.products.get(product) or {}).get("excluded") or {}) | set(inp.discovered.get(product) or {})
    if name in ids:
        return name
    hits = sorted(t for t in ids if t.endswith("/" + name))
    return hits[0] if hits else None


def source_facts(inp: Inputs, sid: str) -> dict:
    m = inp.source_manifest(sid)
    f: dict = {}
    if m:
        f["upstream_rows"] = m["rows"]
        f["columns"] = len(m["schema"])
        mp = inp.mapping(sid)
        if mp:
            used: set[str] = set()
            for spec in mp["fields"].values():
                used |= set(spec["from"]) if isinstance(spec["from"], list) else {spec["from"]}
            used -= {"_lon", "_lat"}
            n = len(used & set(m["schema"]))
            f["mapped"] = f"partial (mapping reads {n} of {len(m['schema'])} columns; no per-column disposition)"
    return f


# --------------------------------------------------------------------------------------------------
# rendering


def _row(cells: dict) -> str:
    vals = [
        str(cells.get(k, DEFAULT if k not in ("publisher", "table", "upstream_rows", "columns", "notes") else ""))
        .replace("|", "\\|")
        .replace("\n", " ")
        for k in CELLS
    ]
    return "| " + " | ".join(vals) + " |"


def generate(root: pathlib.Path | None = None) -> str:
    inp = Inputs(pathlib.Path(root) if root else config.ROOT)
    used: set[tuple[str, str]] = set()
    parts: list[str] = [inp.known["preamble"].rstrip("\n"), ""]
    for sec in inp.known["sections"]:
        rows = []
        for row in sec.get("rows") or []:
            cells = dict(row)
            match = row.get("match") or {}
            if "source" in match:
                for k, v in source_facts(inp, match["source"]).items():
                    cells[k] = v
            if "product" in match:
                tid = find_table(inp, match["product"], match["table"])
                facts = table_facts(inp, match["product"], tid) if tid else None
                if facts:
                    used.add((match["product"], tid))
                    notes = facts.pop("notes")
                    cells.update(facts)
                    cells["notes"] = "; ".join(x for x in [row.get("notes", ""), *notes] if x)
            cells["upstream_rows"] = _n(cells.get("upstream_rows", ""))
            cells["columns"] = _n(cells.get("columns", ""))
            rows.append(cells)
        parts.append("## " + sec["title"].format(n=len(rows)))
        parts.append("")
        if sec.get("text"):
            parts += [sec["text"].rstrip("\n"), ""]
        if rows:
            parts += [HEADER, *[_row(c) for c in rows], ""]
    # tables of products that no hand-written row describes
    extra: list[dict] = []
    for product in sorted(set(inp.products) | set(inp.stage)):
        ids = set((inp.products.get(product) or {}).get("tables") or {}) | set(
            (inp.stage.get(product) or {}).get("tables") or {}
        )
        ids |= set((inp.products.get(product) or {}).get("excluded") or {}) | set(inp.discovered.get(product) or {})
        for tid in sorted(ids):
            if (product, tid) in used:
                continue
            facts = table_facts(inp, product, tid)
            if facts is None:
                continue
            notes = facts.pop("notes")
            extra.append(
                {
                    "publisher": inp.publisher(product),
                    "table": f"{product}: `{tid}`",
                    "notes": "; ".join(notes),
                    "upstream_rows": _n(facts.pop("upstream_rows", "")),
                    "columns": _n(facts.pop("columns", "")),
                    **facts,
                }
            )
    if extra:
        parts += [
            "## Tables of the evidence layer (generated from the manifests)",
            "",
            "Raw landed, staged and tests are read from `data/manifests/{products,stage,ledger}/`; the other cells are `not started` "
            "until a mapping, a view or a page exists for the table.",
            "",
            HEADER,
            *[_row(c) for c in extra],
            "",
        ]
    return "\n".join(parts).rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ama.completeness", description="Generate docs/SOURCE-COMPLETENESS.md.")
    ap.add_argument(
        "--check", action="store_true", help="fail if the committed file differs from what would be generated"
    )
    args = ap.parse_args(argv)
    path = config.ROOT / "docs" / "SOURCE-COMPLETENESS.md"
    text = generate()
    if args.check:
        if not path.exists() or path.read_text() != text:
            print(
                "completeness: docs/SOURCE-COMPLETENESS.md is stale; run `python -m ama.completeness` and commit the result",
                file=sys.stderr,
            )
            return 1
        print("completeness: docs/SOURCE-COMPLETENESS.md is current")
        return 0
    changed = not path.exists() or path.read_text() != text
    if changed:
        path.write_text(text)
    print(f"completeness: {'wrote' if changed else 'unchanged'} {path.relative_to(config.ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
