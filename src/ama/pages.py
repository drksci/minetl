"""Files for the app in apps/web/public/, written from gold and the dossier registry (Track B).

    python -m ama.pages          # after `python -m ama.explore`; then `npm run build` in apps/web

Python writes every file the app serves as data; the app only renders it (docs/SPEC-APP.md
sections 1 and 4). Written into ``apps/web/public/``, every file git-ignored (each is derived from
gold, ``site/`` or the registry, so a committed copy would go stale under a parallel change):

- ``<assets>/data/pages/summary.json``: edition, site count, regions, source count.
- ``<assets>/data/gold/``: the gold files the explorer reads (a copy of ``data/gold``).
- ``<assets>/explore/``: a copy of the explorer's scripts and stylesheets from ``site/`` (unchanged)
  plus its ``config.json`` (map library choice: Mapbox or the open map).
- ``<assets>/data/pages/explorer.json``: the explorer's page shell read from ``site/index.html``
  (title, description, the body's attributes and its top-level elements as HTML), which the app's
  ``/<base>-explore`` route renders (SPEC-APP slice 3); ``site/index.html`` stays the one source of
  the explorer's markup.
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
from html.parser import HTMLParser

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


def _copy_tree(
    src: pathlib.Path, dst: pathlib.Path, patterns: tuple[str, ...] = ("**/*",), keep: tuple[str, ...] = ()
) -> list[pathlib.Path]:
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
        if (
            len(direct) > SPLIT_BY_FIRST
        ):  # many entries beside a revalidated one (the site shards): one rule per first character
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
    rules: list[tuple[str, str]] = [
        (f"/{base}", NO_CACHE),
        (f"/{base}-explore", NO_CACHE),
        (f"/{assets}/_app/*", IMMUTABLE),
        (f"/{assets}/{sitepages.CSS_NAME}", NO_CACHE),
    ]
    rules += _data_rules(data_files, f"/{assets}/data/")
    if imagery:
        rules.append((f"/{assets}/imagery/*", IMMUTABLE))
    if len(rules) > MAX_HEADER_RULES:
        raise ValueError(f"{len(rules)} _headers rules; Workers allows {MAX_HEADER_RULES}")
    return "# generated by python -m ama.pages; do not edit\n" + "".join(
        f"{p}\n  Cache-Control: {v}\n" for p, v in rules
    )


# The explorer's page, as the app renders it (SPEC-APP slice 3): site/index.html stays the one source of
# its markup, and the app's route renders it. Read with the standard library's parser, so nesting,
# void elements and quoting follow HTML's own rules. Anything in the file the route would silently
# drop (another script, another stylesheet, other head content) is refused here, so a change to
# site/index.html that needs the route changed fails the build instead of disappearing.
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
HEAD_KNOWN = {
    ("meta", "charset"),
    ("meta", "viewport"),
    ("meta", "description"),
    ("link", "icon"),
    ("link", "stylesheet"),
    ("title", ""),
}
STYLESHEETS = ["tokens.css", "app.css"]  # the root route already loads tokens.css; the explorer route adds app.css
MODULE = "app.js"


class _Shell(HTMLParser):
    def __init__(self, src: str):
        super().__init__(convert_charrefs=False)
        starts, n = [], 0
        for line in src.splitlines(keepends=True):
            starts.append(n)
            n += len(line)
        self.src, self.line_starts = src, starts
        self.where = "top"  # top, head, body
        self.depth = 0  # element depth inside <body>
        self.open: dict | None = None  # the top-level body element being read
        self.title: list[str] | None = None
        self.out: dict = {
            "elements": [],
            "stylesheets": [],
            "module": None,
            "description": None,
            "title": None,
            "body": {},
        }

    def _at(self) -> int:
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag == "head":
            self.where = "head"
        elif tag == "body":
            self.where, self.out["body"] = "body", a
        elif self.where == "head":
            kind = a.get("name") or a.get("rel") or ("charset" if "charset" in a else "")
            if (tag, "" if tag == "title" else kind) not in HEAD_KNOWN:
                raise ValueError(f"site/index.html: <{tag} {a}> in <head> is not rendered by the app's explorer route")
            if tag == "title":
                self.title = []
            elif kind == "description":
                self.out["description"] = a.get("content", "")
            elif kind == "stylesheet":
                self.out["stylesheets"].append(a["href"])
        elif self.where == "body":
            if self.depth == 0:
                if tag == "script":
                    if a.get("type") != "module" or not a.get("src") or self.out["module"]:
                        raise ValueError(
                            f"site/index.html: a <script> other than the one module ({a}) is not run by the app's explorer route"
                        )
                    self.out["module"] = a["src"]
                else:
                    self.open = {"tag": tag, "attrs": a, "inner": self._at() + len(self.get_starttag_text())}
            if tag not in VOID:
                self.depth += 1

    def handle_startendtag(self, tag, attrs):
        if self.where == "body" and self.depth == 0:
            raise ValueError(f"site/index.html: a self-closing <{tag}/> at the top of <body> is not supported")
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.where == "body":
            self.depth -= 1

    def handle_endtag(self, tag):
        if tag == "title" and self.title is not None:
            self.out["title"], self.title = "".join(self.title).strip(), None
        elif tag == "head":
            self.where = "top"
        elif tag == "body":
            self.where = "top"
        elif self.where == "body" and tag not in VOID:
            self.depth -= 1
            if self.depth == 0 and self.open is not None:
                if tag != self.open["tag"]:
                    raise ValueError(f"site/index.html: <{self.open['tag']}> closed by </{tag}>")
                o = self.open
                self.out["elements"].append(
                    {"tag": o["tag"], "attrs": o["attrs"], "html": self.src[o["inner"] : self._at()]}
                )
                self.open = None

    def handle_data(self, data):
        if self.title is not None:
            self.title.append(data)
        elif self.where == "body" and self.depth == 0 and data.strip():
            raise ValueError(f"site/index.html: text at the top of <body> ({data.strip()[:40]!r}) is not rendered")


def explorer_shell(index_html: str) -> dict:
    """The explorer's page from ``site/index.html``, for the app's ``/<base>-explore`` route: title,
    description, the body's attributes and each top-level body element as its tag, attributes and
    inner HTML (byte for byte). The route links the stylesheets itself and imports the one module."""
    p = _Shell(index_html)
    p.feed(index_html)
    p.close()
    s = p.out
    if s["stylesheets"] != STYLESHEETS or s["module"] != MODULE or not s["elements"] or not s["title"]:
        raise ValueError(
            f"site/index.html: expected stylesheets {STYLESHEETS}, module {MODULE}, a title and body content; "
            f"found {s['stylesheets']}, {s['module']}, {s['title']!r}, {len(s['elements'])} elements"
        )
    return {
        "v": 1,
        "title": s["title"],
        "description": s["description"] or "",
        "body": s["body"],
        "elements": s["elements"],
    }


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


def write(
    public: pathlib.Path | None = None,
    manifest: pathlib.Path | None = None,
    dry_run: bool = False,
    only_manifest: bool = False,
) -> dict:
    public = public or PUBLIC
    d = dossier()
    base, assets = f"dossier-{d['name']}", d["assets"]
    out = public / assets
    imagery = imagery_display.load()
    built = sitepages.write(
        public, GOLD, base, assets, d["host"], manifest or MANIFEST, CSS, dry_run, only_manifest, imagery
    )
    if dry_run or only_manifest:
        return {"base": base, **{k: v for k, v in built.items() if k != "landing"}}
    _write(
        out / "data" / "pages" / "summary.json",
        json.dumps({**summary(extra=built["landing"]), "base": base, "host": d["host"]}, indent=2, sort_keys=True)
        + "\n",
    )
    # attributes keep their order in site/index.html, so no sort_keys
    _write(
        out / "data" / "pages" / "explorer.json",
        json.dumps(explorer_shell((SITE / "index.html").read_text()), indent=2) + "\n",
    )
    data_files = _copy_tree(GOLD, out / "data" / "gold")
    sites = sorted(
        p.relative_to(out / "data") for p in (out / "data" / "sites").glob("*.json")
    )  # the site payload shards (D87)
    data_files = sorted(
        [pathlib.Path("gold") / f for f in data_files]
        + [pathlib.Path("pages") / n for n in ("explorer.json", "summary.json")]
        + sites
    )
    explorer_files = _copy_tree(SITE, out / "explore", ("*.css", "*.js"), keep=("config.json",))
    _write(out / "explore" / "config.json", map_config())
    # the explorer's page is the app's prerendered route since slice 3; a copy left by an earlier run would shadow it
    (public / f"{base}-explore.html").unlink(missing_ok=True)
    _write(public / "_redirects", redirects(base))
    chips = imagery_display.copy_assets(imagery, out)  # content-addressed previews: cached for good
    _write(public / "_headers", headers(base, assets, data_files, imagery=bool(chips)))
    return {
        "base": base,
        "assets": assets,
        "data_files": len(data_files),
        "explorer_files": len(explorer_files),
        "imagery_chips": len(chips),
        **{k: v for k, v in built.items() if k != "landing"},
    }


def main(argv: list[str] | None = None) -> int:
    """``python -m ama.pages`` writes the app's files and the static pages. ``--dry-run`` reports against the committed
    manifest and writes nothing; ``--manifest`` writes only the manifest."""
    args = list(argv if argv is not None else sys.argv[1:])
    r = write(dry_run="--dry-run" in args, only_manifest="--manifest" in args)
    counts = (
        f"{r['pages']} files ({r['index_pages']} index first pages; {r['site_pages']:,} site payloads of {r['sites']:,} sites in {r['shards']:,} shards, "
        f"n={r['buckets']:,}, largest {r['shard_max']:,} bytes, total {r['shard_total']:,} bytes; {r['thin']:,} thin): "
        f"{r['added']} added, {r['changed']} changed, {r['removed']} removed, {r['unchanged']} unchanged"
    )
    if "--dry-run" in args:
        print(f"pages (dry run, nothing written): {counts}")
        return 0
    if "--manifest" in args:
        print(f"pages: manifest written: {counts}")
        return 0
    print(
        f"pages: {r['base']} -> apps/web/public ({r['data_files']} data files, {r['explorer_files']} explorer files; {counts})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
