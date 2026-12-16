"""The AI reading of a site's chips, everything but the call (SPEC-UOD section 7; SPEC-IMAGERY rule 4).

Pure and offline: the request a site would send (system prompt, the two previews, the record facts, the output
schema), its cache key, a token and cost estimate, the validation of an answer and the inferred record kept for it.
Nothing here imports an LLM client or touches the network (SPEC section 13); `scripts/imagery_analyse.py` makes the
call, under the caps of `catalog/imagery/analysis.yaml`, from a hand-dispatched workflow only (D15).

An answer is an inferred value: stored apart in `data/imagery/<selection>/analysis.jsonl`, never in a gold column, with
its basis (model, prompt version, pipeline, the exact images and facts), the date and an uncalibrated confidence.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import pathlib

import duckdb
import yaml

from .. import config

ANALYSIS_YAML = config.CATALOG / "imagery" / "analysis.yaml"
GOLD = config.DATA / "gold"
ROLES = (("current", "Recent Sentinel-2 chip"), ("earliest", "Early Landsat chip"))
FEATURES = ("pits", "dumps", "tailings", "roads_tracks", "clearing", "water", "structures")


def load_config() -> dict:
    return yaml.safe_load(ANALYSIS_YAML.read_text())


def inline_schema(schema: dict) -> dict:
    """The output schema with its local $refs written out (one self-contained object for the request)."""
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].rsplit("/", 1)[1]]))
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node
    return walk(schema)


def validate(value, schema: dict, path: str = "$") -> list[str]:
    """Errors of `value` against the subset of JSON Schema the output schema uses (no dependency)."""
    t = schema.get("type")
    if t == "object":
        if not isinstance(value, dict):
            return [f"{path}: not an object"]
        errs = [f"{path}: missing {k}" for k in schema.get("required", []) if k not in value]
        if schema.get("additionalProperties") is False:
            errs += [f"{path}: unexpected {k}" for k in value if k not in schema.get("properties", {})]
        for k, sub in schema.get("properties", {}).items():
            if k in value:
                errs += validate(value[k], sub, f"{path}.{k}")
        return errs
    if t == "array":
        if not isinstance(value, list):
            return [f"{path}: not an array"]
        return [e for i, v in enumerate(value) for e in validate(v, schema.get("items", {}), f"{path}[{i}]")]
    if t == "string":
        if not isinstance(value, str):
            return [f"{path}: not a string"]
        if "enum" in schema and value not in schema["enum"]:
            return [f"{path}: {value!r} not in {schema['enum']}"]
    return []


def site_facts(ama_ids: list[str], admin1: str, country: str, gold: pathlib.Path = GOLD) -> dict[str, dict]:
    """The record facts sent with the chips: name, commodity, status, workings by type, depth, length, remarks."""
    con = duckdb.connect()
    path = gold / "sites" / country / f"{admin1}.parquet"
    cur = con.execute("select ama_id, name, primary_commodity, commodity_codes, status, depth_m, depth_m__note, length_m, size_class, "
                      "description, locality from read_parquet(?) where ama_id in (select unnest(?)) order by ama_id", [str(path), ama_ids])
    cols = [d[0] for d in cur.description]
    out = {r[0]: dict(zip(cols, r)) for r in cur.fetchall()}
    views = gold / "views" / "workings_summary"
    cur = con.execute(f"select ama_id, working_type, stated_presence, stated_count, positioned_count, max_depth_m from "
                      f"read_parquet('{views.as_posix()}/**/*.parquet') where ama_id in (select unnest(?)) order by ama_id, working_type", [ama_ids])
    for a, wt, presence, stated, positioned, depth in cur.fetchall():
        if a in out and (presence == "PRESENT" or (positioned or 0) > 0):
            n = max(stated or (1 if presence == "PRESENT" else 0), positioned or 0)
            out[a].setdefault("workings", []).append(f"{wt.lower().replace('_', ' ')}: {n}" + (f" (deepest {depth:g} m)" if depth is not None else ""))
    for d in out.values():
        d["commodity_codes"] = list(d["commodity_codes"] or [])
        d.setdefault("workings", [])
    return out


def facts_text(f: dict) -> str:
    keep = {k: f[k] for k in ("name", "primary_commodity", "commodity_codes", "status", "workings", "depth_m", "depth_m__note",
                              "length_m", "size_class", "locality", "description") if f.get(k) not in (None, "", [])}
    return json.dumps(keep, sort_keys=True, ensure_ascii=False)


def chip_caption(rec: dict) -> str:
    return (f"{rec['acquired_at'][:10]}, {rec['platform']}, {rec['gsd_m']:g} m pixels, cloud over the chip {rec['cloud_cover_chip']:g} %")


def cache_key(model: str, prompt_version: str, chips: list[dict]) -> str:
    """Results are cached by the exact images, the prompt version and the model: a rerun with these unchanged costs nothing."""
    doc = {"model": model, "prompt_version": prompt_version, "images": sorted(f"{c['chip_id']}|{c['preview_sha256']}" for c in chips)}
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()


def request(cfg: dict, site: dict, chips: dict[str, dict], previews: dict[str, bytes], facts: str) -> dict:
    """The Messages API parameters for one site (images as base64 JPEG; structured output by JSON schema)."""
    content: list[dict] = [{"type": "text", "text": f"Site {site['ama_id']}. Chips follow, each preceded by its caption."}]
    for role, label in ROLES:
        if role in chips:
            content.append({"type": "text", "text": f"{label}: {chip_caption(chips[role])}."})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                         "data": base64.standard_b64encode(previews[role]).decode()}})
        else:
            content.append({"type": "text", "text": f"{label}: none available (no clear scene)."})
    content.append({"type": "text", "text": f"<record>{facts}</record>"})
    return {"model": cfg["model"], "max_tokens": cfg["max_tokens"], "system": cfg["system"],
            "output_config": {"effort": cfg["effort"], "format": {"type": "json_schema", "schema": inline_schema(cfg["schema"])}},
            "messages": [{"role": "user", "content": content}]}


def image_tokens(width: int, height: int) -> int:
    """Claude's documented approximation for an image: width x height / 750."""
    return -(-width * height // 750)


def estimate(cfg: dict, params: dict, preview_px: int) -> dict:
    """Tokens and dollars for one request: text at about 3.5 characters a token, images by area; output expected and capped."""
    text = params["system"] + json.dumps(params["output_config"]) + "".join(
        b.get("text", "") for b in params["messages"][0]["content"] if b["type"] == "text")
    images = sum(1 for b in params["messages"][0]["content"] if b["type"] == "image")
    tin = -(-len(text) * 2 // 7) + images * image_tokens(preview_px, preview_px)
    price = cfg["prices_usd_per_mtok"][cfg["model"]]
    exp_out, max_out = cfg["expected_output_tokens"], cfg["max_tokens"]
    return {"input_tokens": tin, "expected_output_tokens": exp_out, "max_output_tokens": max_out,
            "expected_usd": (tin * price["input"] + exp_out * price["output"]) / 1e6,
            "max_usd": (tin * price["input"] + max_out * price["output"]) / 1e6}


def cost(cfg: dict, model: str, usage: dict) -> float:
    price = cfg["prices_usd_per_mtok"][model]
    return (usage.get("input_tokens", 0) * price["input"] + usage.get("output_tokens", 0) * price["output"]) / 1e6


def record(cfg: dict, site: dict, chips: dict[str, dict], facts: str, finding: dict, key: str, as_of: str, usage: dict,
           model: str, stop_reason: str) -> dict:
    """The inferred record (SPEC-UOD 4.1 and 7): the value, `inferred` provenance, an uncalibrated confidence and the basis."""
    return {"ama_id": site["ama_id"], "finding": finding, "provenance": "inferred", "calibrated": False,
            "confidence": min(0.9, cfg["confidence_values"][finding["confidence"]]), "confidence_grade": finding["confidence"],
            "basis": {"kind": "inferred", "model": model, "prompt_version": cfg["prompt_version"], "pipeline": cfg["pipeline"],
                      "effort": cfg["effort"]},
            "inputs": {"images": [{"role": r, "chip_id": chips[r]["chip_id"], "preview_sha256": chips[r]["preview_sha256"],
                                   "item_id": chips[r]["item_id"], "acquired_at": chips[r]["acquired_at"]} for r, _ in ROLES if r in chips],
                       "facts_sha256": hashlib.sha256(facts.encode()).hexdigest()},
            "analysed_on": as_of, "cache_key": key, "usage": usage, "stop_reason": stop_reason}
