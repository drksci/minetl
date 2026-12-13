"""The app's data files (src/ama/pages.py -> apps/web/public/, docs/SPEC-APP.md section 4)."""
import fnmatch
import hashlib
import json
import pathlib
import re

import pytest

from ama import config, pages

GOLD = config.DATA / "gold"


@pytest.fixture(scope="module")
def two_runs(tmp_path_factory):
    out = []
    for i in (1, 2):
        public = tmp_path_factory.mktemp(f"public{i}")
        pages.write(public, manifest=public / "manifest.json")
        out.append(public)
    return out


def _tree(root: pathlib.Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def test_output_is_byte_identical_across_two_runs(two_runs):
    a, b = (_tree(p) for p in two_runs)
    assert a == b and len(a) > 40


def test_a_second_run_into_the_same_directory_rewrites_nothing(two_runs):
    public = two_runs[0]
    before = {p: p.stat().st_mtime_ns for p in public.rglob("*") if p.is_file()}
    pages.write(public, manifest=public / "manifest.json")
    assert before == {p: p.stat().st_mtime_ns for p in public.rglob("*") if p.is_file()}


def test_summary_counts_equal_golds(two_runs):
    d = pages.dossier()
    s = json.loads((two_runs[0] / d["assets"] / "data" / "pages" / "summary.json").read_text())
    index = json.loads((GOLD / "index.json").read_text())
    reg = json.loads((GOLD / "regions.json").read_text())
    ex = json.loads((GOLD / "explore" / "all.json").read_text())
    assert s["sites"] == ex["n"] == index["points"]["all"]["n"] == sum(c["sites"] for c in reg["countries"])
    assert {r["code"]: (r["name"], r["sites"]) for r in s["regions"]} == {r["code"]: (r["name"], r["sites"]) for r in reg["regions"]}
    assert [r["sites"] for r in s["regions"]] == sorted((r["sites"] for r in reg["regions"]), reverse=True)
    assert s["sources"] == len(json.loads((GOLD / "sources.json").read_text()))
    assert re.fullmatch(r"[0-9a-f]{12}", s["edition"]) and list(s) == sorted(s)


def test_redirects_lines():
    assert pages.redirects("dossier-ama").splitlines()[1:] == [
        "/dossier-ama/explore /dossier-ama-explore 301",
        "/dossier-ama/ /dossier-ama 301",
        "/dossier-ama/* /dossier-ama-:splat 301",
    ]


def test_the_registry_names_the_base_not_the_code():
    d = pages.dossier()
    assert d["name"] == "ama" and d["assets"] == "dossier-ama-assets"
    assert "dossier-ama" not in pathlib.Path(pages.__file__).read_text()
    assert pages.dossier("goldspur")["assets"] == "dossier-goldspur-assets"


def _rules(text: str) -> list[tuple[str, str]]:
    lines = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    assert len(lines) % 2 == 0
    return [(lines[i], lines[i + 1].strip().removeprefix("Cache-Control: ")) for i in range(0, len(lines), 2)]


def test_headers_cover_every_file_once_and_never_overlap(two_runs):
    public = two_runs[0]
    d = pages.dossier()
    base, assets = f"dossier-{d['name']}", d["assets"]
    rules = _rules((public / "_headers").read_text())
    assert 0 < len(rules) <= pages.MAX_HEADER_RULES
    # Workers static assets: `*` is a splat that crosses slashes; matching rules add together
    match = lambda pat, path: re.fullmatch(re.escape(pat).replace(r"\*", ".*"), path) is not None
    files = [f"/{p.relative_to(public)}" for p in sorted((public / assets / "data").rglob("*")) if p.is_file()]
    assert len(files) > 20
    for f in files:
        hits = [(pat, v) for pat, v in rules if match(pat, f)]
        assert len(hits) == 1, (f, hits)
        assert hits[0][1] == (pages.NO_CACHE if f.rsplit("/", 1)[1] in pages.REVALIDATE else pages.DATA_CACHE), f
    # the built app files carry a content hash and are immutable; pages are revalidated
    assert [v for pat, v in rules if match(pat, f"/{assets}/_app/index-DdiclxJz.js")] == [pages.IMMUTABLE]
    for page in (f"/{base}", f"/{base}-explore"):
        assert [v for pat, v in rules if match(pat, page)] == [pages.NO_CACHE]
    assert not [1 for pat, _ in rules if match(pat, f"/{assets}/_app/x") and not pat.endswith("_app/*")]


def test_explorer_page_points_at_the_assets_and_moves_a_query_into_its_hash(two_runs):
    d = pages.dossier()
    html = (two_runs[0] / f"dossier-{d['name']}-explore.html").read_text()
    src = (config.ROOT / "site" / "index.html").read_text()
    for ref in ("tokens.css", "app.css", "app.js"):
        assert f'"{d["assets"]}/explore/{ref}"' in html and f'"{ref}"' not in html
    assert html.replace(pages.QUERY_SHIM, "").replace(f'{d["assets"]}/explore/', "") == src
    # copies of the explorer's files, unchanged
    for name in ("app.js", "db.js", "map.js", "index.html"):
        assert (two_runs[0] / d["assets"] / "explore" / name).read_bytes() == (config.ROOT / "site" / name).read_bytes()


def test_map_config_is_maplibre_unless_a_public_token_is_supplied(monkeypatch):
    monkeypatch.delenv("AMA_MAP", raising=False)
    monkeypatch.delenv("MAPBOX_PUBLIC_TOKEN", raising=False)
    assert json.loads(pages.map_config()) == {"map": "maplibre"}
    monkeypatch.setenv("MAPBOX_PUBLIC_TOKEN", "pk.abc.def")
    assert json.loads(pages.map_config()) == {"map": "maplibre"}  # AMA_MAP not chosen
    monkeypatch.setenv("AMA_MAP", "mapbox")
    assert json.loads(pages.map_config()) == {"map": "mapbox", "mapboxToken": "pk.abc.def"}
    monkeypatch.setenv("MAPBOX_PUBLIC_TOKEN", "sk.secret")
    with pytest.raises(ValueError) as e:
        pages.map_config()
    assert "sk.secret" not in str(e.value)


# ---- the index hierarchy (docs/SPEC-APP.md section 3a, D80) ----------------------------------------

def _pages(public: pathlib.Path) -> dict[str, dict]:
    folder = public / pages.dossier()["assets"] / "pages"
    return {p.stem: json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))}


def test_a_second_run_on_unchanged_data_adds_changes_and_removes_nothing(two_runs):
    manifest = two_runs[0] / "manifest.json"
    again = pages.write(two_runs[0], manifest=manifest, dry_run=True)
    assert again["added"] == again["changed"] == again["removed"] == 0 and again["unchanged"] == again["pages"] > 300


def test_a_dry_run_writes_nothing(tmp_path):
    r = pages.write(tmp_path / "public", manifest=tmp_path / "m.json", dry_run=True)
    assert r["added"] == r["pages"] and not list(tmp_path.rglob("*"))


def test_the_committed_manifest_is_what_the_generator_produces(two_runs):
    """The manifest is committed with the data (D80): regenerate it when gold or the page data changes."""
    assert json.loads(pages.MANIFEST.read_text()) == json.loads((two_runs[0] / "manifest.json").read_text())


def test_a_changed_page_is_the_only_one_rewritten(tmp_path, two_runs, monkeypatch):
    manifest = tmp_path / "m.json"
    manifest.write_text((two_runs[0] / "manifest.json").read_text())
    data = json.loads(manifest.read_text())
    data["pages"]["queensland"] = "stale"
    data["pages"]["no-longer-a-page"] = "x"
    manifest.write_text(json.dumps(data))
    r = pages.write(two_runs[0], manifest=manifest, dry_run=True)
    assert (r["changed"], r["removed"], r["added"]) == (1, 1, 0)
    assert r["report"]["changed"] == ["queensland"] and r["report"]["removed"] == ["no-longer-a-page"]


def test_index_pages_are_ontology_only_and_in_order(two_runs):
    ps = _pages(two_runs[0])
    reg = {r["name"]: r["sites"] for r in json.loads((GOLD / "regions.json").read_text())["regions"]}
    assert set(reg) <= {p["h1"].removeprefix("Mine sites in ") for p in ps.values()}
    status_labels = set(pages.sitepages.Vocab().status_label.values())
    for slug, p in ps.items():
        assert p["total"] >= pages.sitepages.MIN_LIST and p["shown"] == len(p["rows"]) == min(p["total"], pages.sitepages.PAGE_SIZE)
        assert p["crumbs"][0] == {"name": "Atlas", "path": "/dossier-ama"} and p["crumbs"][-1]["path"] is None
        assert p["explore"].startswith("/dossier-ama-explore?") and "leg=0" in p["explore"]
        assert sum(s["n"] for s in p["status"]) == p["total"] and sum(d["n"] for d in p["depth"]) == p["total"]
        assert {s["label"] for s in p["status"]} <= status_labels
        names = [r[1].casefold() for r in p["rows"] if r[1]]
        assert names == sorted(names)
        # no source id anywhere in the data a page is made from, and the retired word only as a site's own name
        assert not re.search(r"\bau_[a-z]+_[a-z]+", json.dumps(p)), slug
        assert "Legacy" not in json.dumps({k: v for k, v in p.items() if k != "rows"}), slug
        assert all(r[0].startswith("/dossier-ama-explore?sel=AMA-") for r in p["rows"])
    for name, n in reg.items():
        assert next(p for p in ps.values() if p["h1"] == f"Mine sites in {name}")["total"] == n
    assert ps["queensland"]["disused"]["label"] == config.ontology("site_status")["group"]["label"]


def test_slugs_do_not_collide_and_the_landing_links_to_region_pages(two_runs):
    d = pages.dossier()
    ps = _pages(two_runs[0])
    slugs = json.loads((two_runs[0] / d["assets"] / "data" / "pages" / "slugs.json").read_text())
    assert slugs["all"] == sorted(ps) and len(set(slugs["all"])) == len(slugs["all"])
    assert not [s for s in ps if s in pages.sitepages.RESERVED or s.startswith(pages.sitepages.RESERVED_PREFIXES) or re.search(r"-page-\d+$", s)]
    summ = json.loads((two_runs[0] / d["assets"] / "data" / "pages" / "summary.json").read_text())
    assert all(r["slug"] in ps for r in summ["regions"]) and all(c["slug"] in ps for g in summ["groups"] for c in g["commodities"])
    assert summ["disused"]["label"] == config.ontology("site_status")["group"]["label"] and summ["host"] == d["host"]


def test_the_sitemaps_list_exactly_the_canonical_index_pages(two_runs):
    d = pages.dossier()
    public = two_runs[0]
    locs = lambda f: re.findall(r"<loc>(.*?)</loc>", (public / f).read_text())  # noqa: E731
    base, host = f"dossier-{d['name']}", d["host"]
    assert locs(f"{base}-sitemap.xml") == [f"https://{host}/{base}-sitemap-pages.xml"]
    urls = locs(f"{base}-sitemap-pages.xml")
    assert len(urls) <= pages.sitepages.SITEMAP_MAX and len(set(urls)) == len(urls)
    assert set(urls) == {f"https://{host}/{base}", f"https://{host}/{base}-explore"} | {f"https://{host}/{base}-{s}" for s in _pages(public)}
