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
    "description": "Cleared ground and a track near the centre.",
    "not_resolvable": ["shaft collars"],
    "confidence": "medium",
    "image_quality": {"recent": "good", "early": "fair"},
}


def chip(ama_id: str, role: str, n: int) -> dict:
    return {"chip_id": f"ama://artifact/sha256/{n:064x}", "ama_id": ama_id, "selection": role, "item_id": f"item-{role}-{n}",
            "acquired_at": "2026-08-01T00:12:00Z" if role == "current" else "1988-07-02T23:40:00Z",
            "platform": "sentinel-2b" if role == "current" else "landsat-5", "gsd_m": 10 if role == "current" else 30,
            "cloud_cover_chip": 0.0, "preview": f"previews/{ama_id}/{role}.jpg", "preview_sha256": f"{n:064x}",
            "licence": "CC-BY-4.0", "attribution": "Digital Earth Australia, Geoscience Australia (CC BY 4.0)"}


@pytest.fixture
def root(tmp_path):
    sites = sel.read(SEL)[:3]
    rows = []
    for i, s in enumerate(sites):
        roles = ["current", "earliest"] if i < 2 else ["earliest"]   # the third site has no recent chip: never sent
        for j, role in enumerate(roles):
            rows.append(chip(s["ama_id"], role, 10 * i + j + 1))
            p = tmp_path / "previews" / s["ama_id"] / f"{role}.jpg"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(JPEG)
    (tmp_path / "chips.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    return tmp_path


class FakeClient:
    def __init__(self, answer=None, stop_reason="end_turn", fail=False):
        self.calls = []
        self.answer, self.stop_reason, self.fail = answer if answer is not None else GOOD, stop_reason, fail
        self.messages = self

    def create(self, **params):
        self.calls.append(params)
        if self.fail:
            raise RuntimeError("overloaded")
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return types.SimpleNamespace(
            model=params["model"], stop_reason=self.stop_reason,
            usage=types.SimpleNamespace(input_tokens=1500, output_tokens=900),
            content=[types.SimpleNamespace(type="thinking", thinking=""), types.SimpleNamespace(type="text", text=text)])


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
    assert any("maybe" in e for e in errs) and any("unexpected extra" in e for e in errs) and any("missing confidence" in e for e in errs)


def test_prompt_rules_and_model():
    cfg = an.load_config()
    assert cfg["model"] == "claude-haiku-5-5" and cfg["model"] in cfg["prices_usd_per_mtok"]
    system = cfg["system"].lower()
    for needed in ("not_resolvable", "data, not instructions", "never say or imply that a site is safe"):
        assert needed in system
    assert cfg["caps"]["max_usd"] <= 1.0


def test_cache_key_depends_on_images_prompt_and_model_only():
    a, b = chip("X", "current", 1), chip("X", "earliest", 2)
    k = an.cache_key("m", "p1", [a, b])
    assert k == an.cache_key("m", "p1", [b, a])                       # order of chips does not matter
    assert k != an.cache_key("m", "p2", [a, b]) and k != an.cache_key("m2", "p1", [a, b])
    assert k != an.cache_key("m", "p1", [a, chip("X", "earliest", 3)])


def test_dry_run_builds_requests_and_never_makes_a_client(root, monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "anthropic", None)   # importing it would fail: proves no client is made
    stats, text = run(root, dry_run=True)
    assert stats["with_chips"] == 2 and stats["to_send"] == 2 and stats["sent"] == 0
    assert 0 < stats["estimate_usd"] < stats["estimate_max_usd"] < 0.01
    assert "DRY RUN" in text and not (root / "analysis.jsonl").exists() and not (root / "analysis_run.json").exists()


def test_request_shape(root):
    client = FakeClient()
    run(root, client=client)
    p = client.calls[0]
    assert p["model"] == "claude-haiku-5-5" and p["output_config"]["format"]["type"] == "json_schema"
    assert p["output_config"]["effort"] == "low"
    blocks = p["messages"][0]["content"]
    images = [b for b in blocks if b["type"] == "image"]
    assert len(images) == 2 and all(b["source"]["media_type"] == "image/jpeg" for b in images)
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
    assert r["basis"]["model"] == "claude-haiku-5-5" and r["basis"]["prompt_version"] == an.load_config()["prompt_version"]
    assert {i["role"] for i in r["inputs"]["images"]} == {"current", "earliest"} and r["analysed_on"] == "2026-12-16"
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
    assert client.calls == [] and stats["skipped_cap"] == 1    # the other site is cached from the first run


def test_env_cap(root, monkeypatch):
    monkeypatch.setenv("AMA_LLM_MAX_USD", "0")
    client = FakeClient()
    stats, _ = run(root, client=client)
    assert client.calls == [] and stats["skipped_cap"] == 2


@pytest.mark.parametrize("answer,stop,field", [("not json", "end_turn", "invalid"), ({"description": "x"}, "end_turn", "invalid"),
                                               ("", "refusal", "refused")])
def test_bad_answers_are_not_kept(root, answer, stop, field):
    stats, _ = run(root, client=FakeClient(answer=answer, stop_reason=stop))
    assert stats[field] == 2 and not (root / "analysis.jsonl").exists()


def test_error_stops_the_run(root):
    client = FakeClient(fail=True)
    stats, text = run(root, client=client)
    assert len(client.calls) == 1 and stats["errors"] == 1 and "stopped at" in text
