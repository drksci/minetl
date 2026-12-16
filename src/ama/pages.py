"""Files for the app in apps/web/public/, written from gold and the dossier registry (Track B).

    python -m ama.pages          # after `python -m ama.explore`; then `npm run build` in apps/web

Python writes every file the app serves as data; the app only renders it (docs/SPEC-APP.md
sections 1 and 4). Written into ``apps/web/public/``, every file git-ignored (each is derived from
gold, ``site/`` or the registry, so a committed copy would go stale under a parallel change):

- ``<assets>/data/pages/summary.json``: edition, site count, regions, source count.
- ``<assets>/data/gold/``: the gold files the explorer reads (a copy of ``data/gold``).
- ``<assets>/explore/``: a copy of ``site/`` (the R2 explorer, unchanged) plus its
  ``config.json`` (map library choice, as ``scripts/build_site.sh`` wrote it).
- ``<base>-explore.html``: ``site/index.html`` with its three file references pointed at
  ``<assets>/explore/`` and one inline line that moves a ``?query`` to the explorer's
  ``#/?query`` hash state before the explorer starts.
- ``<assets>/imagery/<ama_id>/<role>-<sha12>.jpg``: the satellite chip previews of the sites that have an AI
  reading (``ama.imagery.display``, from ``data/imagery/``), content-addressed and cached for good.
- ``_redirects`` and ``_headers``: from ``catalog/dossiers.yaml``; no dossier name is written here.

``<base>`` is ``dossier-<name>`` and ``<assets>`` the ``assets`` value of the registry entry
(``catalog/dossiers.yaml``; docs/SPEC-PERMALINKS.md section 1).

Deterministic: no clock, no randomness, sorted keys and a fixed file order; a file is rewritten
only when its bytes change.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import shutil
import sys

import yaml

from . import config, sitepages
from .imagery import display as imagery_display

PUBLIC = config.ROOT / "apps" / "web" / "public"
SITE = config.ROOT / "site"
GOLD = config.DATA / "gold"
CSS = config.ROOT / "apps" / "web" / "src" / "styles" / "app.css"  # also the generated pages' stylesheet
MANIFEST = config.DATA / "pages" / "manifest.json"  # committed: the content hash of every generated page (D80)
MAX_HEADER_RULES = 100  # Workers static assets limit
SPLIT_BY_FIRST = 20  # a split directory with more entries than this gets one cache rule per first character

NO_CACHE = "no-cache"
IMMUTABLE = "public, max-age=31536000, immutable"
DATA_CACHE = "public, max-age=300, stale-while-revalidate=86400"
# Files that change on every release are revalidated; everything else under data/ is cached briefly.
REVALIDATE = ("index.json", "sources.json")


def dossier(name: str | None = None) -> dict:
    """The registry entry this app serves: ``AMA_DOSSIER`` or the first entry of the registry."""
    entries = yaml.safe_load((config.CATALOG / "dossiers.yaml").read_text())["dossiers"]
    name = name or os.environ.get("AMA_DOSSIER") or entries[0]["name"]
    return next(d for d in entries if d["name"] == name)


def _write(path: pathlib.Path, data: bytes | str) -> None:
    """Write only when the bytes differ, so an unchanged rebuild touches nothing."""
    data = data.encode() if isinstance(data, str) else data
    if not (path.exists() and path.read_bytes() == data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _copy_tree(src: pathlib.Path, dst: pathlib.Path, patterns: tuple[str, ...] = ("**/*",), keep: tuple[str, ...] = ()) -> list[pathlib.Path]:
    """Mirror the files of ``src`` matching ``patterns`` into ``dst``: a file is copied only when its
    bytes differ, and a file in ``dst`` that is neither copied nor named in ``keep`` is removed.
    Returns the relative paths copied, sorted."""
    files = sorted({p.relative_to(src) for pat in patterns for p in src.glob(pat) if p.is_file()})
    for rel in files:
        target = dst / rel
        if not (target.exists() and target.read_bytes() == (src / rel).read_bytes()):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / rel, target)
    present = set(files) | {pathlib.Path(k) for k in keep}
    for p in sorted(dst.rglob("*"), reverse=True) if dst.exists() else []:
        if p.is_file() and p.relative_to(dst) not in present:
            p.unlink()
        elif p.is_dir() and not any(p.iterdir()):
            p.rmdir()
    return files


def summary(gold: pathlib.Path | None = None, extra: dict | None = None) -> dict:
    """Landing page data: counts from gold's own files; ``extra`` is ``sitepages``' landing part
    (region slugs, commodity groups, the status group's words), which replaces the plain regions."""
    gold = gold or GOLD
    index_bytes = (gold / "index.json").read_bytes()
    index = json.loads(index_bytes)
    reg = json.loads((gold / index["regions"]).read_text())
    sources = json.loads((gold / "sources.json").read_text())
    regions = [{"code": r["code"], "name": r["name"], "sites": r["sites"]} for r in reg["regions"]]
    return {
        # the edition names what the page was built from: a hash of gold's index, never a clock
        "edition": hashlib.sha256(index_bytes).hexdigest()[:12],
        "regions": sorted(regions, key=lambda r: (-r["sites"], r["code"])),
        "sites": sum(c["sites"] for c in reg["countries"]),
        "sources": len(sources),
        **(extra or {}),
    }


def redirects(base: str) -> str:
    """Old nested paths to the flat ones (D69). Rules are matched top down."""
    return (
        "# generated by python -m ama.pages; do not edit\n"
        f"/{base}/explore /{base}-explore 301\n"
        f"/{base}/ /{base} 301\n"
        f"/{base}/* /{base}-:splat 301\n"
    )


def _data_rules(files: list[pathlib.Path], base_url: str) -> list[tuple[str, str]]:
    """Cache rules for every file under the data directory with no two rules overlapping.

    A directory with no revalidated file below it is one ``dir/*`` rule; a directory that has
    one is split, so its files and subdirectories get a rule each.
    """
    def walk(prefix: tuple[str, ...], members: list[tuple[str, ...]]) -> list[tuple[str, str]]:
        direct = sorted({m[len(prefix)] for m in members if len(m) > len(prefix)})
        out = []
        if len(direct) > SPLIT_BY_FIRST:  # many entries beside a revalidated one (the site shards): one rule per first character
            groups: dict[str, list[str]] = {}
            for name in direct:
                groups.setdefault(name[0], []).append(name)
            direct = []
            for ch, names in sorted(groups.items()):
                below = [m for m in members if m[len(prefix)][0] == ch]
                if any(m[-1] in REVALIDATE for m in below):
                    direct += names
                else:
                    out.append((base_url + "/".join(prefix + (ch,)) + "*", DATA_CACHE))
        for name in direct:
            below = [m for m in members if m[: len(prefix) + 1] == prefix + (name,)]
            is_file = any(len(m) == len(prefix) + 1 for m in below)
            path = base_url + "/".join(prefix + (name,))
            if is_file:
                out.append((path, NO_CACHE if name in REVALIDATE else DATA_CACHE))
            elif any(m[-1] in REVALIDATE for m in below):
                out.extend(walk(prefix + (name,), below))
            else:
                out.append((path + "/*", DATA_CACHE))
        return out
    return walk((), [p.parts for p in files])


def headers(base: str, assets: str, data_files: list[pathlib.Path], imagery: bool = False) -> str:
    """Cloudflare ``_headers``: hashed app files immutable, data briefly cached, pages revalidated.
    Matching rules are additive on Workers static assets, so none may overlap."""
    rules: list[tuple[str, str]] = [(f"/{base}", NO_CACHE), (f"/{base}-explore", NO_CACHE), (f"/{assets}/_app/*", IMMUTABLE), (f"/{assets}/{sitepages.CSS_NAME}", NO_CACHE)]
    rules += _data_rules(data_files, f"/{assets}/data/")
    if imagery:
        rules.append((f"/{assets}/imagery/*", IMMUTABLE))
    if len(rules) > MAX_HEADER_RULES:
        raise ValueError(f"{len(rules)} _headers rules; Workers allows {MAX_HEADER_RULES}")
    return "# generated by python -m ama.pages; do not edit\n" + "".join(f"{p}\n  Cache-Control: {v}\n" for p, v in rules)


# The explorer keeps its state in the URL hash (#/?a1=...). A link to the page with a plain
# query (/<base>-explore?a1=AU-QLD, which the landing page and forwarded old links use) is moved
# into that hash before app.js runs. It runs only when the hash names no route.
QUERY_SHIM = (
    '<script>if(location.search&&!location.hash){history.replaceState(null,"",location.pathname+"#/"+location.search)}</script>\n'
)


def explore_html(index_html: str, assets: str) -> str:
    """``site/index.html`` served from the root: stylesheet and script references point at the assets."""
    out = index_html
    for ref in ("tokens.css", "app.css", "app.js"):
        out, n = re.subn(rf'(href|src)="{re.escape(ref)}"', rf'\1="{assets}/explore/{ref}"', out)
        if n != 1:
            raise ValueError(f"site/index.html: expected one reference to {ref}, found {n}")
    if "<head>\n" not in out:
        raise ValueError("site/index.html: no <head> line to put the query shim after")
    return out.replace("<head>\n", "<head>\n" + QUERY_SHIM, 1)


def map_config() -> str:
    """The map library choice read by ``site/map.js``, as ``scripts/build_site.sh`` wrote it: Mapbox
    only when ``AMA_MAP=mapbox`` and a public ``pk.`` token is supplied (the token is URL-restricted
    in the Mapbox account and goes to this git-ignored file only; it is never printed)."""
    token = os.environ.get("MAPBOX_PUBLIC_TOKEN", "")
    if os.environ.get("AMA_MAP") == "mapbox" and token:
        if not re.fullmatch(r"pk\.[A-Za-z0-9._-]+", token):
            raise ValueError("MAPBOX_PUBLIC_TOKEN is not a public pk. token (value not shown)")
        return json.dumps({"map": "mapbox", "mapboxToken": token}, separators=(",", ":")) + "\n"
    return '{"map":"maplibre"}\n'


def write(public: pathlib.Path | None = None, manifest: pathlib.Path | None = None, dry_run: bool = False, only_manifest: bool = False) -> dict:
    public = public or PUBLIC
    d = dossier()
    base, assets = f"dossier-{d['name']}", d["assets"]
    out = public / assets
    imagery = imagery_display.load()
    built = sitepages.write(public, GOLD, base, assets, d["host"], manifest or MANIFEST, CSS, dry_run, only_manifest, imagery)
    if dry_run or only_manifest:
        return {"base": base, **{k: v for k, v in built.items() if k != "landing"}}
    _write(out / "data" / "pages" / "summary.json", json.dumps({**summary(extra=built["landing"]), "base": base, "host": d["host"]}, indent=2, sort_keys=True) + "\n")
    data_files = _copy_tree(GOLD, out / "data" / "gold")
    sites = sorted(p.relative_to(out / "data") for p in (out / "data" / "sites").glob("*.json"))  # the site payload shards (D87)
    data_files = sorted([pathlib.Path("gold") / f for f in data_files] + [pathlib.Path("pages") / "summary.json"] + sites)
    explorer_files = _copy_tree(SITE, out / "explore", ("*.html", "*.css", "*.js"), keep=("config.json",))
    _write(out / "explore" / "config.json", map_config())
    _write(public / f"{base}-explore.html", explore_html((SITE / "index.html").read_text(), assets))
    _write(public / "_redirects", redirects(base))
    chips = imagery_display.copy_assets(imagery, out)   # content-addressed previews: cached for good
    _write(public / "_headers", headers(base, assets, data_files, imagery=bool(chips)))
    return {"base": base, "assets": assets, "data_files": len(data_files), "explorer_files": len(explorer_files), "imagery_chips": len(chips),
            **{k: v for k, v in built.items() if k != "landing"}}


def main(argv: list[str] | None = None) -> int:
    """``python -m ama.pages`` writes the app's files and the static pages. ``--dry-run`` reports against the committed
    manifest and writes nothing; ``--manifest`` writes only the manifest."""
    args = list(argv if argv is not None else sys.argv[1:])
    r = write(dry_run="--dry-run" in args, only_manifest="--manifest" in args)
    counts = (f"{r['pages']} files ({r['index_pages']} index first pages; {r['site_pages']:,} site payloads of {r['sites']:,} sites in {r['shards']:,} shards, "
              f"n={r['buckets']:,}, largest {r['shard_max']:,} bytes, total {r['shard_total']:,} bytes; {r['thin']:,} thin): "
              f"{r['added']} added, {r['changed']} changed, {r['removed']} removed, {r['unchanged']} unchanged")
    if "--dry-run" in args:
        print(f"pages (dry run, nothing written): {counts}")
        return 0
    if "--manifest" in args:
        print(f"pages: manifest written: {counts}")
        return 0
    print(f"pages: {r['base']} -> apps/web/public ({r['data_files']} data files, {r['explorer_files']} explorer files; {counts})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
