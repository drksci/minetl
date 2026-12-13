"""The app's data files (src/ama/pages.py -> apps/web/public/, docs/SPEC-APP.md section 4)."""
import fnmatch
import hashlib
import json
import pathlib
import re

import pytest

from ama import config, pagehtml, pages, pagestore, sitepages

GOLD = config.DATA / "gold"


@pytest.fixture(scope="module")
def two_runs(tmp_path_factory):
    out = []
    for i in (1, 2):
        public = tmp_path_factory.mktemp(f"public{i}")
        pages.write(public, manifest=public / "manifest.json", bucket=pagestore.DirBucket(public.parent / (public.name + "-bucket")))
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
    pages.write(public, manifest=public / "manifest.json", bucket=pagestore.DirBucket(public.parent / (public.name + "-bucket")))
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


# ---- the generated pages (docs/SPEC-APP.md section 3a, D80) -------------------------------------------

@pytest.fixture(scope="module")
def atlas():
    d = pages.dossier()
    return sitepages.Atlas(GOLD, f"dossier-{d['name']}", d["host"])


def _bucket(public: pathlib.Path) -> pathlib.Path:
    return public.parent / (public.name + "-bucket")


def test_a_second_run_on_unchanged_data_adds_changes_and_removes_nothing(two_runs):
    public = two_runs[0]
    again = pages.write(public, manifest=public / "manifest.json", bucket=pagestore.DirBucket(_bucket(public)), dry_run=True)
    assert again["added"] == again["changed"] == again["removed"] == 0 and again["unchanged"] == again["pages"] > 130_000
    # and a real second run stores nothing in the bucket
    real = pages.write(public, manifest=public / "manifest.json", bucket=pagestore.DirBucket(_bucket(public)))
    assert real["bucket"]["stored"] == real["bucket"]["removed"] == 0 and real["bucket"]["unchanged"] > 130_000


def test_a_dry_run_writes_nothing(tmp_path):
    r = pages.write(tmp_path / "public", manifest=tmp_path / "m.json", dry_run=True)
    assert r["added"] == r["pages"] and not list(tmp_path.rglob("*"))


def test_the_committed_manifest_is_what_the_generator_produces(two_runs):
    """The manifest is committed with the data (D80): `python -m ama.pages --manifest` regenerates it."""
    assert json.loads(pages.MANIFEST.read_text()) == json.loads((two_runs[0] / "manifest.json").read_text())


def test_only_a_changed_page_is_stored_again(two_runs):
    public = two_runs[0]
    bucket = pagestore.DirBucket(_bucket(public))
    stored = pagestore.read_manifest(bucket)
    stored["s/" + next(k for k in stored if k.startswith("s/"))[2:]] = "stale"
    stored["l/retired-page-2"] = "x"
    pagestore.write_manifest(bucket, stored)
    bucket.put("l/retired-page-2", b"old")
    r = pages.write(public, manifest=public / "manifest.json", bucket=bucket)["bucket"]
    assert (r["stored"], r["removed"]) == (1, 1) and bucket.get("l/retired-page-2") is None


def test_the_bucket_holds_every_site_and_later_page_and_the_static_files_every_first_page(two_runs, atlas):
    public = two_runs[0]
    bucket = pagestore.DirBucket(_bucket(public))
    m = pagestore.read_manifest(bucket)
    sites = [k for k in m if k[0] == "s"]
    assert len(sites) == len(atlas.sites) == 135_963 and all(k[0] in "sl" for k in m)
    firsts = sorted(p.name for p in public.glob("dossier-ama-*.html") if p.name != "dossier-ama-explore.html")
    assert len(firsts) == 301 and not [k for k in m if k[0] == "i"]
    # every object is a complete document that names its own slug first
    for key in sorted(sites)[:: len(sites) // 200]:
        doc = bucket.get(key).decode()
        slug = re.match(r"<!doctype html><!--u:([^ >]+)-->", doc).group(1)
        assert slug.endswith(key[2:]) and f'rel="canonical" href="https://{pages.dossier()["host"]}/dossier-ama-{slug}"' in doc
        assert doc.count("<h1>") == 1 and "Open in the explorer" in doc and 'id="sources"' in doc and '"@type":"Place"' in doc and '"BreadcrumbList"' in doc


def test_pages_are_ontology_only_and_in_order(two_runs, atlas):
    ctx = pagehtml.Ctx("dossier-ama", "dossier-ama-assets", "drksci.com", atlas.source_blocks())
    reg = {r["name"]: r["sites"] for r in json.loads((GOLD / "regions.json").read_text())["regions"]}
    status_labels = set(atlas.vocab.status_label.values())
    seen = 0
    for key, p in atlas.all_pages():
        if key[0] == "s":
            continue
        seen += 1
        assert p["total"] >= sitepages.MIN_LIST and p["pages"] == max(1, -(-p["total"] // sitepages.PAGE_SIZE))
        assert p["crumbs"][0] == {"name": "Atlas", "path": "/dossier-ama"} and p["crumbs"][-1]["path"] is None
        assert len(p["rows"]) == p["last"] - p["first"] + 1 <= sitepages.PAGE_SIZE
        names = [r[1].casefold() for r in p["rows"] if r[1]]
        assert names == sorted(names)
        if p["page"] == 1:
            assert key == f"i/{p['slug']}" and p["explore"].startswith("/dossier-ama-explore?") and "leg=0" in p["explore"]
            assert sum(s["n"] for s in p["status"]) == p["total"] == sum(d["n"] for d in p["depth"])
            assert {s["label"] for s in p["status"]} <= status_labels and p["disused"]["label"] == atlas.vocab.disused
            if p["kind"] == "region":
                assert reg[p["h1"].removeprefix("Mine sites in ")] == p["total"]
        else:
            assert key == f"l/{p['slug']}" and p["slug"].endswith(f"-page-{p['page']}")
        # no source id on an index page; the retired word is not a label (a site may be named Legacy)
        text = re.sub(r"<script.*?</script>|<ol class=\"sites\".*?</ol>", "", pagehtml.render_index(ctx, p), flags=re.S)
        assert not re.search(r"\bau_[a-z]+_[a-z]+|Legacy", text), key
        assert all(not re.search(r"\bau_[a-z]+_", json.dumps(v)) for v in p.values())
    assert seen > 1_900


def test_site_pages_name_a_source_only_in_the_attribution_block(atlas):
    ctx = pagehtml.Ctx("dossier-ama", "dossier-ama-assets", "drksci.com", atlas.source_blocks())
    for s in atlas.sites[:: len(atlas.sites) // 300]:
        doc = pagehtml.render_site(ctx, atlas.card(s))
        body = re.sub(r'<section aria-labelledby="attribution-h".*?</section>|<script.*?</script>', "", doc, flags=re.S)
        assert not re.search(r"\bau_[a-z]+_[a-z]+", doc) and all(sources["title"] not in body for sources in map(atlas.source_blocks().get, s["sources"]))
        assert re.search(r"Licence: <a href=\"[^\"]+\">[^<]+</a>", doc)


def test_slugs_do_not_collide_and_every_url_is_unique(atlas):
    slugs = [k[2:] for k, _ in atlas.all_pages() if k[0] != "s"] + [s["slug"] for s in atlas.sites]
    assert len(set(slugs)) == len(slugs)
    assert not [s for s in atlas.regions.values() if s["slug"] in sitepages.RESERVED]
    ids = {s["id10"] for s in atlas.sites}
    assert not [s for s in slugs[: len(slugs) - len(atlas.sites)] if s[-10:] in ids]  # an index slug never ends in a live id
    assert all(len(s["slug"]) <= sitepages.ids.MAX_SITE_SLUG + 11 and s["slug"].endswith(s["id10"]) for s in atlas.sites)
    assert all(ids_ := sitepages.ids.from_site_permalink("/dossier-ama-" + s["slug"]).segments[0] == s["id10"] for s in atlas.sites[:1000]) and ids_


def test_the_landing_links_to_region_pages_and_reads_the_status_group(two_runs):
    d = pages.dossier()
    summ = json.loads((two_runs[0] / d["assets"] / "data" / "pages" / "summary.json").read_text())
    for r in summ["regions"]:
        assert (two_runs[0] / f"dossier-ama-{r['slug']}.html").exists()
    for g in summ["groups"]:
        assert all((two_runs[0] / f"dossier-ama-{c['slug']}.html").exists() for c in g["commodities"])
    assert summ["disused"]["label"] == config.ontology("site_status")["group"]["label"] and summ["host"] == d["host"]


def test_the_sitemaps_list_exactly_the_canonical_pages(two_runs, atlas):
    d = pages.dossier()
    public = two_runs[0]
    locs = lambda f: re.findall(r"<loc>(.*?)</loc>", (public / f).read_text())  # noqa: E731
    base, host = f"dossier-{d['name']}", d["host"]
    names = [u.rsplit("/", 1)[1] for u in locs(f"{base}-sitemap.xml")]
    assert names == sorted(names) and f"{base}-sitemap-pages.xml" in names and all((public / n).exists() for n in names)
    listed = [u for n in names if "sites" in n for u in locs(n)]
    assert sorted(listed) == sorted(f"https://{host}/{base}-{s['slug']}" for s in atlas.sites)
    for n in names:
        assert len(locs(n)) <= sitepages.SITEMAP_MAX
    pages_ = locs(f"{base}-sitemap-pages.xml")
    firsts = [k[2:] for k, _ in atlas.all_pages() if k[0] != "s"]
    assert sorted(pages_) == sorted([f"https://{host}/{base}", f"https://{host}/{base}-explore"] + [f"https://{host}/{base}-{s}" for s in firsts])


def test_the_bucket_stores_nothing_without_credentials(monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    with pytest.raises(pagestore.MissingCredentials):
        pagestore.R2Bucket("drksci-ama-pages")
    assert pages.main(["--upload"]) == 3
