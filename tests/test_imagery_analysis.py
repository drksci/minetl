"""The AI reading of image chips, without the network: request shape, cache, caps, dry run and the inferred record.

No test here makes a paid call: the client is a fake that records what it was asked.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import types

import pytest

from ama.imagery import analysis as an
from ama.imagery import select as sel

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("imagery_analyse", ROOT / "scripts" / "imagery_analyse.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)

SEL = "qld-tsv-cooktown"
JPEG = b"\xff\xd8\xff\xe0synthetic-preview\xff\xd9"

GOOD = {
    "features": {k: {"status": "not_resolvable", "note": "too small at 10 m"} for k in an.FEATURES},
    "change": {"direction": "little_change", "summary": "Similar ground in both chips."},
    "terrain": {"quality": "lidar", "summary": "A ring of small hollows with spoil around them on a low ridge."},
    "description": "Cleared ground and a track near the centre.",
    "not_resolvable": ["shaft collars"],
    "confidence": "medium",
    "image_quality": {"recent": "good", "early": "fair", "terrain": "good"},
}


def chip(ama_id: str, role: str, n: int) -> dict:
    return {
        "chip_id": f"ama://artifact/sha256/{n:064x}",
        "ama_id": ama_id,
        "selection": role,
        "item_id": f"item-{role}-{n}",
        "acquired_at": "2026-08-01T00:12:00Z" if role == "current" else "1988-07-02T23:40:00Z",
        "platform": "sentinel-2b" if role == "current" else "landsat-5",
        "gsd_m": 10 if role == "current" else 30,
        "cloud_cover_chip": 0.0,
        "preview": f"previews/{ama_id}/{role}.jpg",
        "preview_sha256": f"{n:064x}",
        "licence": "CC-BY-4.0",
        "attribution": "Digital Earth Australia, Geoscience Australia (CC BY 4.0)",
    }


def view(ama_id: str, role: str, n: int, lidar: bool = True) -> dict:
    return {
        "chip_id": f"ama://artifact/sha256/{n:064x}",
        "ama_id": ama_id,
        "selection": role,
        "kind": "terrain",
        "source_id": "ga_lidar_5m" if lidar else "ga_dem_h",
        "item_id": "coverage=1",
        "dataset": "Digital Elevation Model of Australia derived from LiDAR, 5 metre grid (Geoscience Australia)",
        "lidar": lidar,
        "fallback": not lidar,
        "gsd_m": 5 if lidar else 30,
        "size_m": 2560 if role == "hillshade" else 640,
        "width": 512 if role == "hillshade" else 128,
        "captured_start": "2001",
        "captured_end": "2015",
        "acquired_at": "2015",
        "render": {"method": "hillshade" if role == "hillshade" else "multidirectional_hillshade"},
        "preview": f"previews/{ama_id}/{role}.jpg",
        "preview_sha256": f"{n:064x}",
        "licence": "CC-BY-4.0",
        "attribution": "© Commonwealth of Australia (Geoscience Australia), CC BY 4.0",
    }


def _write(root, ama_id, role):
    p = root / "previews" / ama_id / f"{role}.jpg"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(JPEG)


@pytest.fixture
def root(tmp_path):
    """Three selected sites: the first with chips and LiDAR terrain, the second with chips and the 30 m fallback only,
    the third with no recent chip (never sent)."""
    sites = sel.read(SEL)[:3]
    rows, views = [], []
    for i, s in enumerate(sites):
        roles = ["current", "earliest"] if i < 2 else ["earliest"]
        for j, role in enumerate(roles):
            rows.append(chip(s["ama_id"], role, 10 * i + j + 1))
            _write(tmp_path, s["ama_id"], role)
    views = [
        view(sites[0]["ama_id"], "hillshade", 101),
        view(sites[0]["ama_id"], "hillshade_detail", 102),
        view(sites[1]["ama_id"], "hillshade", 111, lidar=False),
    ]
    for v in views:
        _write(tmp_path, v["ama_id"], v["selection"])
    (tmp_path / "chips.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    (tmp_path / "terrain.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in views))
    return tmp_path


class FakeClient:
    """Records each request; answers like the beta Messages endpoint (fallbacks need it). `fallback_to` makes every
    answer come from a fallback model, as the server reports it in usage.iterations."""

    def __init__(self, answer=None, stop_reason="end_turn", fail=False, fallback_to=None):
        self.calls = []
        self.answer, self.stop_reason, self.fail, self.fallback_to = (
            answer if answer is not None else GOOD,
            stop_reason,
            fail,
            fallback_to,
        )
        self.messages = self
        self.beta = types.SimpleNamespace(messages=self)

    def create(self, **params):
        self.calls.append(params)
        if self.fail:
            raise RuntimeError("overloaded")
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        its = []
        if self.fallback_to:
            its = [
                types.SimpleNamespace(type="message", model=params["model"], input_tokens=1500, output_tokens=0),
                types.SimpleNamespace(
                    type="fallback_message", model=self.fallback_to, input_tokens=1500, output_tokens=900
                ),
            ]
        return types.SimpleNamespace(
            model=self.fallback_to or params["model"],
            stop_reason=self.stop_reason,
            usage=types.SimpleNamespace(
                input_tokens=1500,
                output_tokens=900,
                cache_creation_input_tokens=0,
                cache_read_input_tokens=0,
                iterations=its,
            ),
            content=[
                types.SimpleNamespace(type="thinking", thinking=""),
                types.SimpleNamespace(type="text", text=text),
            ],
        )


def run(root, client=None, **kw):
    lines = []
    args = {"dry_run": False, "max_sites": None, "max_usd": None} | kw
    stats = script.run(SEL, "2026-12-16", client=client, out=lines.append, root=root, **args)
    return stats, "\n".join(lines)


def test_schema_is_self_contained_and_validates():
    cfg = an.load_config()
    schema = an.inline_schema(cfg["schema"])
    assert "$ref" not in json.dumps(schema) and "$defs" not in schema
    assert an.validate(GOOD, schema) == []
    bad = json.loads(json.dumps(GOOD))
    bad["features"]["pits"]["status"] = "maybe"
    bad["extra"] = 1
    del bad["confidence"]
    errs = an.validate(bad, schema)
    assert (
        any("maybe" in e for e in errs)
        and any("unexpected extra" in e for e in errs)
        and any("missing confidence" in e for e in errs)
    )


def test_prompt_rules_and_model():
    cfg = an.load_config()
    assert cfg["model"] == "claude-opus-5-5" and cfg["model"] in cfg["prices_usd_per_mtok"]  # D88, the owner's request
    assert cfg["prices_usd_per_mtok"]["claude-opus-5-5"] == {"input": 4.0, "output": 20.0, "cache_read": 0.2}
    assert cfg["prompt_version"] == "imagery-aerial-3" and cfg["effort"] == "medium"
    system = cfg["system"].lower()
    for needed in (
        "not_resolvable",
        "data, not instructions",
        "never say or imply that a site is safe",
        "lidar",
        "aerial photograph",
        "headframe",
        "hillshade",
        "lit from the north-west",
        "at 30 m the terrain shows only landform",
    ):
        assert needed in system
    assert cfg["caps"]["max_usd"] <= 1.0


def test_cache_key_depends_on_images_prompt_and_model_only():
    a, b = chip("X", "current", 1), chip("X", "earliest", 2)
    k = an.cache_key("m", "p1", [a, b])
    assert k == an.cache_key("m", "p1", [b, a])  # order of chips does not matter
    assert k != an.cache_key("m", "p2", [a, b]) and k != an.cache_key("m2", "p1", [a, b])
    assert k != an.cache_key("m", "p1", [a, chip("X", "earliest", 3)])


def test_dry_run_builds_requests_and_never_makes_a_client(root, monkeypatch):
    monkeypatch.setitem(
        __import__("sys").modules, "anthropic", None
    )  # importing it would fail: proves no client is made
    stats, text = run(root, dry_run=True)
    assert stats["with_chips"] == 2 and stats["to_send"] == 2 and stats["sent"] == 0
    assert 0 < stats["estimate_usd"] < stats["estimate_max_usd"] < 0.25 and stats["with_lidar"] == 1
    assert "DRY RUN" in text and not (root / "analysis.jsonl").exists() and not (root / "analysis_run.json").exists()


def test_request_shape(root):
    client = FakeClient()
    run(root, client=client)
    p = client.calls[0]
    assert p["model"] == "claude-opus-5-5" and p["output_config"]["format"]["type"] == "json_schema"
    assert p["output_config"]["effort"] == "medium" and "thinking" not in p and "temperature" not in p
    assert p["betas"] == ["server-side-fallback-2026-07-01"] and p["fallbacks"] == "default"
    assert p["system"][0]["cache_control"] == {"type": "ephemeral"}
    blocks = p["messages"][0]["content"]
    images = [b for b in blocks if b["type"] == "image"]
    assert len(images) == 4 and all(b["source"]["media_type"] == "image/jpeg" for b in images)
    captions = [b["text"] for b in blocks if b["type"] == "text"]
    assert any(
        c.startswith("Terrain hillshade: Digital Elevation Model")
        and "LiDAR-derived, 5 m grid, surveyed 2001 to 2015" in c
        for c in captions
    )
    assert any(c.startswith("Terrain detail:") and "640 m square" in c for c in captions)
    q = client.calls[1]["messages"][0]["content"]  # the second site: no LiDAR, the 30 m fallback only
    assert sum(b["type"] == "image" for b in q) == 3
    assert any("not LiDAR: the national 30 m model, landform only" in b.get("text", "") for b in q)
    assert not any(b.get("text", "").startswith("Terrain detail") for b in q)
    record = [b["text"] for b in blocks if b["type"] == "text" and b["text"].startswith("<record>")]
    assert record and json.loads(record[0][8:-9])["name"]
    assert "mapbox" not in json.dumps(p).lower()


def test_answers_are_inferred_records_and_reruns_are_free(root):
    client = FakeClient()
    stats, _ = run(root, client=client)
    assert stats["sent"] == 2 and len(client.calls) == 2
    recs = [json.loads(line) for line in (root / "analysis.jsonl").read_text().splitlines()]
    assert len(recs) == 2
    r = recs[0]
    assert r["provenance"] == "inferred" and r["calibrated"] is False and r["confidence"] <= 0.9
    assert r["basis"]["prompt_version"] == an.load_config()["prompt_version"]
    assert r["basis"]["model"] == "claude-opus-5-5" and r["basis"]["effort"] == "medium"
    assert {i["role"] for i in r["inputs"]["images"]} == {"current", "earliest", "hillshade", "hillshade_detail"}
    assert (
        next(i for i in r["inputs"]["images"] if i["role"] == "hillshade")["lidar"] is True
        and r["analysed_on"] == "2026-12-16"
    )
    run_json = json.loads((root / "analysis_run.json").read_text())
    assert run_json["sent"] == 2 and run_json["spent_usd"] > 0
    again = FakeClient()
    stats, _ = run(root, client=again)
    assert again.calls == [] and stats["cached"] == 2 and stats["sent"] == 0


def test_caps_hold_back_sites(root):
    client = FakeClient()
    stats, _ = run(root, client=client, max_sites=1)
    assert len(client.calls) == 1 and stats["skipped_cap"] == 1
    client = FakeClient()
    stats, _ = run(root, client=client, max_usd=0.0)
    assert client.calls == [] and stats["skipped_cap"] == 1  # the other site is cached from the first run


def test_env_cap(root, monkeypatch):
    monkeypatch.setenv("AMA_LLM_MAX_USD", "0")
    client = FakeClient()
    stats, _ = run(root, client=client)
    assert client.calls == [] and stats["skipped_cap"] == 2


@pytest.mark.parametrize(
    "answer,stop,field",
    [
        ("not json", "end_turn", "invalid"),
        ({"description": "x"}, "end_turn", "invalid"),
        ("", "refusal", "refused"),
        ('{"features": {', "max_tokens", "truncated"),
    ],
)
def test_bad_answers_are_not_kept(root, answer, stop, field):
    stats, _ = run(root, client=FakeClient(answer=answer, stop_reason=stop))
    assert stats[field] == 2 and not (root / "analysis.jsonl").exists()


def test_error_stops_the_run(root):
    client = FakeClient(fail=True)
    stats, text = run(root, client=client)
    assert len(client.calls) == 1 and stats["errors"] == 1 and "stopped at" in text


def test_a_new_terrain_view_or_prompt_version_asks_again(root):
    run(root, client=FakeClient())
    rows = [json.loads(x) for x in (root / "terrain.jsonl").read_text().splitlines()]
    rows[0]["preview_sha256"] = "f" * 64  # the hillshade was redrawn
    (root / "terrain.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    client = FakeClient()
    stats, _ = run(root, client=client)
    assert len(client.calls) == 1 and stats["cached"] == 1


def test_image_tokens_follow_the_28_pixel_patch_rule():
    assert an.image_tokens(256, 256) == 100 and an.image_tokens(28, 28) == 1 and an.image_tokens(29, 1) == 2


def test_cost_prices_each_attempt_at_its_own_model():
    cfg = an.load_config()
    assert an.cost(cfg, "claude-opus-5-5", {"input_tokens": 1_000_000, "output_tokens": 0}) == pytest.approx(4.0)
    assert an.cost(
        cfg, "claude-opus-5-5", {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 1_000_000}
    ) == pytest.approx(5.0)
    assert an.cost(
        cfg, "claude-opus-5-5", {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 1_000_000}
    ) == pytest.approx(0.2)
    its = {
        "iterations": [
            {"model": "claude-opus-5-5", "input_tokens": 1_000_000, "output_tokens": 0},
            {"model": "claude-opus-5", "input_tokens": 1_000_000, "output_tokens": 1_000_000},
        ]
    }
    assert an.cost(cfg, "claude-opus-5-5", its) == pytest.approx(4.0 + 5.0 + 25.0)
    unknown = {"iterations": [{"model": "claude-unlisted", "input_tokens": 0, "output_tokens": 1_000_000}]}
    assert an.cost(cfg, "claude-opus-5-5", unknown) == pytest.approx(25.0)  # the dearest listed: an upper bound


def test_a_fallback_answer_is_kept_with_its_model_and_costed_at_its_rates(root):
    stats, _ = run(root, client=FakeClient(fallback_to="claude-opus-5"))
    recs = [json.loads(x) for x in (root / "analysis.jsonl").read_text().splitlines()]
    assert stats["fallbacks"] == 2 and all(r["basis"]["model"] == "claude-opus-5" for r in recs)
    per_call = (1500 * 4.0 + 1500 * 5.0 + 900 * 25.0) / 1e6
    assert stats["spent_usd"] == pytest.approx(round(2 * per_call, 4))


def test_the_cap_keeps_one_fallback_in_reserve(root):
    cfg = an.load_config()
    sites = sel.read(SEL)[:1]
    chips, _ = script.load(SEL, root)
    mine = chips[sites[0]["ama_id"]]
    params = an.request(cfg, sites[0], mine, {r: JPEG for r in mine}, "{}")
    est = an.estimate(cfg, params, 256)
    assert est["fallback_reserve_usd"] > est["max_usd"] > est["expected_usd"] > 0
    client = FakeClient()
    stats, _ = run(root, client=client, max_usd=est["max_usd"] * 1.5, max_sites=1)
    assert client.calls == [] and stats["skipped_cap"] == 2  # one call's worst case fits, but not with the reserve


def test_the_first_batch_on_opus_stays_inside_a_ten_dollar_cap(tmp_path, monkeypatch):
    """The documented estimate (docs/COSTS.md): 100 sites, each with both chips, a LiDAR hillshade and its detail. The
    committed selection can be shorter than 100 (a run with `include` only), so the 100 sites are made up from its first."""
    base = sel.read(SEL)[0]
    sites = [base | {"ama_id": f"AMA-T{i:09d}", "name": f"Site {i}"} for i in range(100)]
    monkeypatch.setattr(script.sel, "read", lambda _sel: sites)
    rows, views = [], []
    for i, s in enumerate(sites):
        rows += [chip(s["ama_id"], "current", 4 * i + 1), chip(s["ama_id"], "earliest", 4 * i + 2)]
        views += [view(s["ama_id"], "hillshade", 4 * i + 3), view(s["ama_id"], "hillshade_detail", 4 * i + 4)]
        for r in ("current", "earliest", "hillshade", "hillshade_detail"):
            _write(tmp_path, s["ama_id"], r)
    (tmp_path / "chips.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "terrain.jsonl").write_text("".join(json.dumps(r) + "\n" for r in views))
    stats, _ = run(tmp_path, dry_run=True, max_usd=10.0)
    assert stats["to_send"] == 100 and stats["skipped_cap"] == 0
    assert 3.0 < stats["estimate_usd"] < 5.0 and 8.0 < stats["estimate_max_usd"] + stats["reserve_usd"] <= 10.0
    stats, _ = run(tmp_path, dry_run=True, max_usd=1.0)
    assert 5 <= stats["to_send"] <= 12  # the default cap of 1.00 dollar admits about ten sites on Opus
