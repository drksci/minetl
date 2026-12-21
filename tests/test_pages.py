"""The app's data files (src/ama/pages.py -> apps/web/public/, docs/SPEC-APP.md section 4)."""

import fnmatch
import hashlib
import json
import pathlib
import re

import pytest

from ama import config, pagehtml, pages, sitepages, sitepayload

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
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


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
    assert {r["code"]: (r["name"], r["sites"]) for r in s["regions"]} == {
        r["code"]: (r["name"], r["sites"]) for r in reg["regions"]
    }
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


def test_explorer_shell_is_site_index_html_element_for_element(two_runs):
    """The app's explorer route renders data/pages/explorer.json (SPEC-APP slice 3): the body of
    site/index.html, top-level element by element, with nothing dropped but the module script."""
    d = pages.dossier()
    shell = json.loads((two_runs[0] / d["assets"] / "data" / "pages" / "explorer.json").read_text())
    src = (config.ROOT / "site" / "index.html").read_text()
    assert shell["v"] == 1 and shell["title"] and shell["description"] and shell["body"].get("data-route") == "atlas"
    body = src[src.index(">", src.index("<body")) + 1 : src.index("</body>")]
    rebuilt = "".join(
        "<"
        + e["tag"]
        + "".join(f' {k}="{v}"' if v else f" {k}" for k, v in e["attrs"].items())
        + ">"
        + e["html"]
        + f"</{e['tag']}>"
        for e in shell["elements"]
    )
    squash = lambda t: re.sub(r">\s+<", "><", t).strip()
    assert squash(rebuilt) + '<script type="module" src="app.js"></script>' == squash(body)
    # the page itself is the app's prerendered route now; no copy of it is written
    assert not (two_runs[0] / f"dossier-{d['name']}-explore.html").exists()
    assert not (two_runs[0] / d["assets"] / "explore" / "index.html").exists()
    # copies of the explorer's files, unchanged
    for name in ("app.js", "db.js", "map.js", "app.css", "tokens.css"):
        assert (two_runs[0] / d["assets"] / "explore" / name).read_bytes() == (config.ROOT / "site" / name).read_bytes()


@pytest.mark.parametrize(
    "html, why",
    [
        (
            '<html><head><title>t</title><link rel="stylesheet" href="tokens.css"><link rel="stylesheet" href="app.css"></head>'
            '<body><div>x</div><script>alert(1)</script><script type="module" src="app.js"></script></body></html>',
            "script",
        ),
        ('<html><head><title>t</title><script src="x.js"></script></head><body><div>x</div></body></html>', "head"),
        (
            '<html><head><title>t</title><link rel="stylesheet" href="tokens.css"><link rel="stylesheet" href="app.css"><link rel="stylesheet" href="more.css"></head>'
            '<body><div>x</div><script type="module" src="app.js"></script></body></html>',
            "stylesheets",
        ),
        (
            '<html><head><title>t</title><link rel="stylesheet" href="tokens.css"><link rel="stylesheet" href="app.css"></head>'
            '<body>loose text<div>x</div><script type="module" src="app.js"></script></body></html>',
            "text",
        ),
    ],
)
def test_explorer_shell_refuses_what_the_route_would_drop(html, why):
    with pytest.raises(ValueError):
        pages.explorer_shell(html)


def test_explorer_shell_keeps_nesting_void_elements_and_entities():
    html = (
        '<html><head><title>t</title><link rel="stylesheet" href="tokens.css"><link rel="stylesheet" href="app.css"></head>'
        '<body data-x="1"><div class="a" hidden><div><input id="q"><br></div>&amp; <b>x</b></div>\n<p>y</p>'
        '<script type="module" src="app.js"></script></body></html>'
    )
    s = pages.explorer_shell(html)
    assert s["body"] == {"data-x": "1"}
    assert [(e["tag"], e["attrs"], e["html"]) for e in s["elements"]] == [
        ("div", {"class": "a", "hidden": ""}, '<div><input id="q"><br></div>&amp; <b>x</b>'),
        ("p", {}, "y"),
    ]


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


@pytest.fixture(scope="module")
def ctx(atlas):
    return pagehtml.Ctx("dossier-ama", "dossier-ama-assets", "drksci.com", atlas.source_blocks())


def _files(public: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p for p in public.glob("dossier-ama-*.html") if p.name != "dossier-ama-explore.html")


def test_a_second_run_on_unchanged_data_adds_changes_and_removes_nothing(two_runs):
    public = two_runs[0]
    again = pages.write(public, manifest=public / "manifest.json", dry_run=True)
    assert (
        again["added"] == again["changed"] == again["removed"] == 0 and again["unchanged"] == again["pages"] > 4_000
    )  # index first pages and the site payload shards (D87)


def test_a_dry_run_writes_nothing(tmp_path):
    r = pages.write(tmp_path / "public", manifest=tmp_path / "m.json", dry_run=True)
    assert r["added"] == r["pages"] and not list(tmp_path.rglob("*"))


def test_the_committed_manifest_is_what_the_generator_produces(two_runs):
    """The manifest is committed with the data (D80): `python -m ama.pages --manifest` regenerates it."""
    assert json.loads(pages.MANIFEST.read_text()) == json.loads((two_runs[0] / "manifest.json").read_text())


def test_one_changed_page_is_the_only_one_reported(two_runs, tmp_path):
    manifest = tmp_path / "m.json"
    data = json.loads((two_runs[0] / "manifest.json").read_text())
    victim = next(k for k in data["pages"] if k.startswith("d/"))  # a site payload shard (D87)
    data["pages"][victim] = "stale"
    data["pages"]["d/999999"] = "x"
    manifest.write_text(json.dumps(data))
    r = pages.write(two_runs[0], manifest=manifest, dry_run=True)
    assert (r["changed"], r["removed"], r["added"]) == (1, 1, 0) and r["report"]["changed"] == [victim]


def test_every_site_a_first_page_lists_has_a_page_and_the_app_stays_under_the_file_limit(two_runs, atlas):
    """D87: site pages are rendered by the Worker from payload shards, so no site HTML file is written."""
    d = pages.dossier()
    files = _files(two_runs[0])
    shards = list((two_runs[0] / d["assets"] / "data" / "sites").glob("*.json"))
    index = json.loads((two_runs[0] / d["assets"] / "data" / "sites" / "index.json").read_text())
    assert (
        index["sites"] == len(atlas.published)
        and len(shards) == len({sitepayload.bucket(f"AMA-{i.upper()}", index["n"]) for i in atlas.published}) + 1
    )
    assert not [p for p in files if re.search(r"-[a-z2-7]{10}\.html$", p.name) and p.name[-15:-5] in atlas.published], (
        "a site page was written as a file"
    )
    listed = {s["id10"] for lst in atlas._lists.values() for s in atlas.first_page_sites(lst)}
    assert listed <= atlas.published, "a site an index page lists would link into the explorer"
    assert len(files) + len(shards) + 700 < 18_000  # the rest of the app is about 700 files; the plan allows 20,000


def test_no_internal_link_is_dead(two_runs, atlas):
    public = two_runs[0]
    have = {p.name for p in public.glob("*.html")} | {"dossier-ama-explore"}
    bad = []
    for p in _files(public):
        for href in re.findall(r'href="(/dossier-ama[^"#?]*)', p.read_text()):
            name = href.lstrip("/")
            if (
                name in ("dossier-ama",)
                or name.startswith("dossier-ama-assets/")
                or name in have
                or f"{name}.html" in have
            ):
                continue
            if name[-10:] in atlas.published:  # a site page: the Worker renders it from its payload (D87)
                continue
            bad.append((p.name, href))
    assert not bad[:5]


def test_titles_and_descriptions_are_unique_across_every_generated_page(two_runs, atlas):
    titles = [s["title"] for s in atlas.sites]
    assert len(set(titles)) == len(titles), "site titles clash across all sites"
    seen: dict[str, str] = {}
    for p in _files(two_runs[0]):
        text = p.read_text()
        title, desc = (
            re.search(pat, text).group(1)
            for pat in (r"<title>(.*?)</title>", r'<meta name="description" content="(.*?)"')
        )
        for kind, val in (("title", title), ("description", desc)):
            assert (kind, val) not in seen, (kind, val, p.name, seen.get((kind, val)))
            seen[(kind, val)] = p.name


def test_site_payloads_carry_what_the_spec_lists(atlas):
    """The page itself is rendered by the Worker (apps/web/src/site, its own tests); this checks what it is given."""
    step = len(atlas.published) // 150
    for i in sorted(atlas.published)[::step]:
        s = atlas._by_id[i]
        p = sitepayload.payload(atlas, s)
        assert p["id"] == s["ama_id"] and (f"{p['slug']}-{i}" if p["slug"] else i) == s["slug"]
        assert p["title"] and s["ama_id"] in p["explorer_href"] and len(p["breadcrumbs"]) >= 2
        assert (p["place"]["lat"], p["place"]["lon"]) == (round(s["lat"], 6), round(s["lon"], 6))
        assert p["sources"] and all(x["name"] and x["licence"] for x in p["sources"])
        assert p.get("noindex", False) == atlas.is_thin(s)
        lede = next(b for sec in p["sections"] if sec["id"] == "summary" for b in sec["blocks"] if b["t"] == "text")[
            "paras"
        ][0]
        assert lede.endswith(".") and len(lede) < 700  # two to four sentences; a name may carry full stops of its own


def test_pages_name_a_source_only_in_the_attribution_block_and_never_use_the_retired_word(two_runs, atlas):
    for p in _files(two_runs[0]):
        doc = p.read_text()
        body = re.sub(r'<script.*?</script>|<section aria-labelledby="attribution-h".*?</section>', "", doc, flags=re.S)
        assert not re.search(r"\bau_[a-z]+_[a-z]+", doc), p.name
        # a site may be named "Legacy": look only outside the site names (list items, nearby sites, h1, title, breadcrumbs)
        chrome = re.sub(r"<(li|h1|title|p class=\"lede\")[ >].*?</(?:li|h1|title|p)>|<meta[^>]*>", "", body, flags=re.S)
        assert "Legacy" not in chrome, p.name


def test_the_workings_are_counts_never_positions(atlas):
    with_work = [i for i in sorted(atlas.published) if atlas._by_id[i]["ama_id"] in atlas.workings][:50]
    assert with_work
    for i in with_work:
        sec = next(x for x in sitepayload.payload(atlas, atlas._by_id[i])["sections"] if x["id"] == "workings")
        text = json.dumps(sec)
        assert (
            sec["title"] == "Recorded workings"
            and sitepayload.WORKINGS_NOTE in text
            and '"lat"' not in text
            and '"lon"' not in text
        )


def test_thin_pages_are_noindex_and_out_of_the_sitemaps(two_runs, atlas):
    public = two_runs[0]
    thin = [i for i in atlas.published if atlas.is_thin(atlas._by_id[i])]
    # Every site has a page since D87 (the 17,000 budget kept thin sites to under a tenth): 13% are thin on 2026-12-14.
    assert thin and len(thin) < len(atlas.published) / 5
    assert all(
        sitepayload.payload(atlas, atlas._by_id[i]).get("noindex") is True for i in thin[:: max(1, len(thin) // 100)]
    )
    listed = {
        u
        for f in public.glob("dossier-ama-sitemap-sites-*.xml")
        for u in re.findall(r"<loc>(.*?)</loc>", f.read_text())
    }
    assert len(listed) == len(atlas.published) - len(thin)
    assert not [i for i in thin if f"https://drksci.com/dossier-ama-{atlas._by_id[i]['slug']}" in listed]
    for f in public.glob("dossier-ama-sitemap*.xml"):
        assert len(re.findall(r"<loc>", f.read_text())) <= sitepages.SITEMAP_MAX


def test_the_worker_can_redirect_to_the_canonical_url_from_the_lookup(two_runs, atlas):
    d = pages.dossier()
    lookup = json.loads((two_runs[0] / d["assets"] / "data" / "pages" / "canonical.json").read_text())
    assert set(lookup) == atlas.published
    for i in sorted(lookup)[:: len(lookup) // 200]:
        s = atlas._by_id[i]
        assert (f"{lookup[i]}-{i}" if lookup[i] else i) == s["slug"]
    assert pages.dossier()["host"] == "drksci.com"


def test_index_pages_are_ontology_only_and_in_order(two_runs, atlas, ctx):
    reg = {r["name"]: r["sites"] for r in json.loads((GOLD / "regions.json").read_text())["regions"]}
    status_labels = set(atlas.vocab.status_label.values())
    for key, p in atlas.all_pages():
        if key[0] != "i":
            continue
        assert p["total"] >= sitepages.MIN_LIST and p["shown"] == len(p["rows"]) == min(p["total"], sitepages.PAGE_SIZE)
        assert p["crumbs"][0] == {"name": "Atlas", "path": "/dossier-ama"} and p["crumbs"][-1]["path"] is None
        assert p["explore"].startswith("/dossier-ama-explore?") and "leg=0" in p["explore"]
        assert sum(s["n"] for s in p["status"]) == p["total"] == sum(d["n"] for d in p["depth"])
        assert {s["label"] for s in p["status"]} <= status_labels and p["disused"]["label"] == atlas.vocab.disused
        names = [r[1].casefold() for r in p["rows"] if r[1]]
        assert names == sorted(names) and all(not r[0].startswith("/") for r in p["rows"])
        if p["kind"] == "region":
            assert reg[p["h1"].removeprefix("Mine sites in ")] == p["total"]
        assert p["intro"] and "percent" in p["intro"][0]


def test_the_landing_links_to_region_pages_and_reads_the_status_group(two_runs):
    d = pages.dossier()
    summ = json.loads((two_runs[0] / d["assets"] / "data" / "pages" / "summary.json").read_text())
    for r in summ["regions"]:
        assert (two_runs[0] / f"dossier-ama-{r['slug']}.html").exists()
    for g in summ["groups"]:
        assert all((two_runs[0] / f"dossier-ama-{c['slug']}.html").exists() for c in g["commodities"])
    assert summ["disused"]["label"] == config.ontology("site_status")["group"]["label"] and summ["host"] == d["host"]


def test_title_and_prose_name_the_same_commodity_first(atlas):
    """Fault 1 (SPEC-MODEL 7.5): the title's commodity is the one the prose, facts and lists name first (was 2,902 pages)."""
    v = atlas.vocab
    differ = 0
    for s in atlas.sites:
        if not s["prim"]:
            continue
        prose = [v.commodity[c]["name"] for c in s["cods"]]
        differ += (
            prose[0] != v.commodity[s["prim"]]["name"]
            or v.commodity[s["prim"]]["name"].lower() not in s["title"].lower()
        )
    assert differ == 0
    albion = next(s for s in atlas.sites if s["ama_id"] == "AMA-A64E6TW247")
    assert albion["cods"][0] == albion["prim"]


# ---- drill-down by kind of working and by depth or length (owner, 2026-12-16) ---------------------------------------


def test_working_facets_group_working_types_and_their_bands_ascend():
    fv = config.ontology("working_facet")
    types = config.ontology("working_type")["terms"]
    members = [m for t in fv["terms"].values() for m in t["members"]]
    assert set(members) <= set(types) and len(members) == len(set(members)), (
        "a member is no working type, or is in two facets"
    )
    assert len({t["slug"] for t in fv["terms"].values()}) == len(fv["terms"])
    for key, m in fv["measures"].items():
        assert m["edges"] == sorted(set(m["edges"])) and m["edges"][0] > 0, key
    assert {t.get("measure") for t in fv["terms"].values()} == {None, "depth", "length"}
    assert all(t.get("one") for t in fv["terms"].values() if t.get("measure"))


def test_bands_read_their_edges():
    v = sitepages.Vocab()
    bands = v.measures["depth"]["bands"]
    assert [b["label"] for b in bands] == [
        "Under 10 m",
        "10 to 30 m",
        "30 to 100 m",
        "100 to 300 m",
        "300 m and more",
        "Not recorded",
    ]
    assert [b["slug"] for b in bands][-2:] == ["300-m-deep-or-more", "depth-not-recorded"]
    assert [v.facet_band("depth", x) for x in (0, 9.9, 10, 99, 300, None)] == [0, 0, 1, 2, 4, 5]
    assert v.measures["length"]["bands"][-2]["phrase"] == "1,000 m long or more"


def test_drill_down_lists_are_subsets_counted_and_bounded(atlas):
    v = atlas.vocab
    lists = atlas._lists
    drill = {k: lst for k, lst in lists.items() if "/working" in lst["kind"]}
    assert 300 < len(drill) < 1_500, len(drill)  # bounded: index pages stay a small part of the 20,000 static files
    for slug, lst in drill.items():
        base = lists[lst["drill"]["base"]["slug"]]
        f = lst["facet"]
        assert len(lst["sites"]) >= sitepages.MIN_LIST and "/working" not in base["kind"]
        assert all(f in s["fac"] for s in lst["sites"]) and {id(s) for s in lst["sites"]} <= {
            id(s) for s in base["sites"]
        }
        chip = next(t for t in base["drill"]["types"] if t["code"] == f)
        m = lst["drill"]["measure"]
        if lst["band"] is None:
            assert chip["slug"] == slug and chip["n"] == len(lst["sites"])
            if m:
                assert sum(b["n"] for b in m["bands"]) == len(lst["sites"])
        else:
            measure = v.facets[f]["measure"]
            assert all(v.facet_band(measure, s["fac"][f]) == lst["band"] for s in lst["sites"])
            assert m["bands"][lst["band"]]["slug"] == slug and m["all"]["slug"] == chip["slug"]
        for t in lst["drill"]["types"]:
            assert t["n"] >= sitepages.MIN_LIST and t["slug"] in lists
        for b in (m or {}).get("bands", []):
            assert (b["slug"] in lists) == (b["n"] >= sitepages.MIN_LIST)
    qld = {t["label"]: t["n"] for t in lists["queensland"]["drill"]["types"]}
    assert {"Shafts", "Adits and tunnels", "Declines and inclines"} <= set(qld) and qld["Shafts"] > 5_000
    assert (
        lists["shafts-100-to-300-m-deep-in-queensland"]["title_of"]
        == "Mine sites with shafts 100 to 300 m deep in Queensland"
    )
    assert lists["shafts-in-queensland"]["children"][0]["slug"] == "gold-shafts-in-queensland"


def test_a_site_is_in_a_facet_by_its_workings_or_its_own_type(atlas):
    v = atlas.vocab
    quarries = [s for s in atlas.sites if s["working_type"] == "QUARRY"]
    assert quarries and all("QUARRY" in s["fac"] for s in quarries)
    linked = [s for s in atlas.sites if any(f == "ADIT" for f, *_ in atlas.workings.get(s["ama_id"], []))]
    assert linked and all("ADIT" in s["fac"] for s in linked)
    shafts = [s for s in atlas.sites if "SHAFT" in s["fac"]]
    measured = [s for s in shafts if s["fac"]["SHAFT"] is not None]
    assert len(measured) > len(shafts) / 2
    assert all(s["fac"]["ADIT"] == s["length_m"] for s in atlas.sites if "ADIT" in s["fac"])
    assert all(s["fac"][f] is None for s in atlas.sites for f in s["fac"] if not v.facets[f].get("measure"))


def test_index_pages_render_the_drill_down_as_links(atlas, ctx):
    pages_ = {
        p["slug"]: p
        for _, p in atlas.all_pages()
        if p["slug"]
        in (
            "queensland",
            "shafts-in-queensland",
            "shafts-100-to-300-m-deep-in-queensland",
            "adits-and-tunnels-in-queensland",
        )
    }
    html = {k: pagehtml.render_index(ctx, p) for k, p in pages_.items()}
    nav = lambda h: re.search(r'<nav class="drill".*?</nav>', h, re.S).group(0)  # noqa: E731
    q = nav(html["queensland"])
    assert (
        re.findall(r'aria-current="page">(\w+)', q) == ["All"]
        and 'href="/dossier-ama-shafts-in-queensland"' in q
        and "Depth" not in q
    )
    band = nav(html["shafts-100-to-300-m-deep-in-queensland"])
    assert re.findall(r'aria-current="page">([^<]+?) <', band) == ["Shafts", "100 to 300 m"]
    assert "deepest recorded shaft" in band and 'id="by-depth"' not in html["shafts-in-queensland"]
    assert 'id="by-depth"' in html[
        "adits-and-tunnels-in-queensland"
    ] and "Length is the site&#x27;s recorded length" in nav(html["adits-and-tunnels-in-queensland"])
    rows = pages_["shafts-100-to-300-m-deep-in-queensland"]["rows"]
    assert rows and all(re.fullmatch(r"depth [\d,.]+ m", r[4]) for r in rows)
    crumbs = [c["name"] for c in pages_["shafts-100-to-300-m-deep-in-queensland"]["crumbs"]]
    assert crumbs == ["Atlas", "Queensland", "Shafts", "100 to 300 m deep"]
