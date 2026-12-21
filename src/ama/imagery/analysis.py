"""The AI reading of a site's chips and terrain views, everything but the call (SPEC-UOD section 7; SPEC-IMAGERY rule 4).

Pure and offline: the request a site would send (system prompt, the satellite previews, the terrain hillshades, the
record facts, the output schema), its cache key, a token and cost estimate, the validation of an answer and the
inferred record kept for it.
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
import math
import pathlib

import duckdb
import yaml

from .. import config

ANALYSIS_YAML = config.CATALOG / "imagery" / "analysis.yaml"
GOLD = config.DATA / "gold"
ROLES = (
    ("current", "Recent Sentinel-2 chip"),
    ("earliest", "Early Landsat chip"),
    ("aerial", "Aerial photograph"),
    ("hillshade", "Terrain hillshade"),
    ("hillshade_detail", "Terrain detail"),
)
FEATURES = (
    "shafts",
    "adits",
    "trenches",
    "pits",
    "dumps",
    "tailings",
    "roads_tracks",
    "clearing",
    "water",
    "structures",
)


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
    cur = con.execute(
        "select ama_id, name, primary_commodity, commodity_codes, status, depth_m, depth_m__note, length_m, size_class, "
        "description, locality from read_parquet(?) where ama_id in (select unnest(?)) order by ama_id",
        [str(path), ama_ids],
    )
    cols = [d[0] for d in cur.description]
    out = {r[0]: dict(zip(cols, r)) for r in cur.fetchall()}
    views = gold / "views" / "workings_summary"
    cur = con.execute(
        f"select ama_id, working_type, stated_presence, stated_count, positioned_count, max_depth_m from "
        f"read_parquet('{views.as_posix()}/**/*.parquet') where ama_id in (select unnest(?)) order by ama_id, working_type",
        [ama_ids],
    )
    for a, wt, presence, stated, positioned, depth in cur.fetchall():
        if a in out and (presence == "PRESENT" or (positioned or 0) > 0):
            n = max(stated or (1 if presence == "PRESENT" else 0), positioned or 0)
            out[a].setdefault("workings", []).append(
                f"{wt.lower().replace('_', ' ')}: {n}" + (f" (deepest {depth:g} m)" if depth is not None else "")
            )
    for d in out.values():
        d["commodity_codes"] = list(d["commodity_codes"] or [])
        d.setdefault("workings", [])
    return out


def facts_text(f: dict) -> str:
    keep = {
        k: f[k]
        for k in (
            "name",
            "primary_commodity",
            "commodity_codes",
            "status",
            "workings",
            "depth_m",
            "depth_m__note",
            "length_m",
            "size_class",
            "locality",
            "description",
        )
        if f.get(k) not in (None, "", [])
    }
    return json.dumps(keep, sort_keys=True, ensure_ascii=False)


def years(rec: dict) -> str:
    """A terrain source's capture period as written: '2019', '2001 to 2015'."""
    a, b = rec.get("captured_start", "")[:4], rec.get("captured_end", "")[:4]
    return a if a == b or not b else (b if not a else f"{a} to {b}")


def chip_caption(rec: dict) -> str:
    if rec.get("kind") == "aerial":
        when = years(rec) or rec.get("acquired_at", "")[:4]
        return (
            f"{rec['dataset']}, {rec['item_title']}, captured {when}, {rec['gsd_m']:g} m pixels shown at "
            f"{rec['view_res_m']:.2g} m, {rec['size_m']:g} m square"
        )
    if rec.get("kind") == "terrain":
        what = "LiDAR-derived" if rec["lidar"] else "not LiDAR: the national 30 m model, landform only"
        light = (
            "lit from four directions, relief exaggerated twice"
            if rec["render"]["method"] != "hillshade"
            else "lit from the north-west"
        )
        return f"{rec['dataset']}, {what}, {rec['gsd_m']:g} m grid, surveyed {years(rec)}, {rec['size_m']:g} m square, {light}"
    return f"{rec['acquired_at'][:10]}, {rec['platform']}, {rec['gsd_m']:g} m pixels, cloud over the chip {rec['cloud_cover_chip']:g} %"


def cache_key(model: str, prompt_version: str, chips: list[dict]) -> str:
    """Results are cached by the exact images, the prompt version and the model: a rerun with these unchanged costs nothing."""
    doc = {
        "model": model,
        "prompt_version": prompt_version,
        "images": sorted(f"{c['chip_id']}|{c['preview_sha256']}" for c in chips),
    }
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()


def request(cfg: dict, site: dict, chips: dict[str, dict], previews: dict[str, bytes], facts: str) -> dict:
    """The Messages API parameters for one site (images as base64 JPEG; structured output by JSON schema). `chips` maps
    a role (current, earliest, hillshade, hillshade_detail) to its record; terrain records carry `kind: terrain`."""
    content: list[dict] = [
        {"type": "text", "text": f"Site {site['ama_id']}. Images follow, each preceded by its caption."}
    ]
    for role, label in ROLES:
        if role in chips:
            content.append({"type": "text", "text": f"{label}: {chip_caption(chips[role])}."})
            content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": base64.standard_b64encode(previews[role]).decode(),
                    },
                }
            )
        elif role == "hillshade":
            content.append({"type": "text", "text": f"{label}: none (no elevation model was read for this site)."})
        elif role == "aerial":
            content.append({"type": "text", "text": f"{label}: none (no aerial photograph covers this site)."})
        elif role != "hillshade_detail" or chips.get("hillshade", {}).get("lidar"):
            content.append({"type": "text", "text": f"{label}: none available (no clear scene)."})
    content.append({"type": "text", "text": f"<record>{facts}</record>"})
    system = [
        {"type": "text", "text": cfg["system"]}
        | ({"cache_control": {"type": "ephemeral"}} if cfg.get("cache_system") else {})
    ]
    return {
        "model": cfg["model"],
        "max_tokens": cfg["max_tokens"],
        "system": system,
        "output_config": {
            "effort": cfg["effort"],
            "format": {"type": "json_schema", "schema": inline_schema(cfg["schema"])},
        },
        "messages": [{"role": "user", "content": content}],
    }


def extras(cfg: dict) -> dict:
    """What the beta endpoint adds: the server-side fallback on a policy decline, when configured."""
    if not cfg.get("fallbacks"):
        return {}
    return {"betas": [cfg["fallback_beta"]], "fallbacks": cfg["fallbacks"]}


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    """A JPEG's (width, height) from its frame header, or None when it is not one (no image library needed)."""
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        m = data[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        seg = int.from_bytes(data[i + 2 : i + 4], "big")
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return int.from_bytes(data[i + 7 : i + 9], "big"), int.from_bytes(data[i + 5 : i + 7], "big")
        i += 2 + seg
    return None


def image_tokens(width: int, height: int) -> int:
    """Visual tokens of an image within the model's limits: one per 28 x 28 patch (the Claude API skill's vision rule)."""
    return math.ceil(width / 28) * math.ceil(height / 28)


def price(cfg: dict, model: str) -> dict:
    """A model's prices; a model not listed (a fallback the server chose) at the dearest listed, an upper bound."""
    table = cfg["prices_usd_per_mtok"]
    if model in table:
        p = dict(table[model])
    else:
        p = {"input": max(v["input"] for v in table.values()), "output": max(v["output"] for v in table.values())}
    p.setdefault("cache_read", p["input"])
    return p


def _text_tokens(text: str) -> int:
    return -(-len(text) * 2 // 7)  # about 3.5 characters a token


def estimate(cfg: dict, params: dict, preview_px: int) -> dict:
    """Tokens and dollars for one request: text at about 3.5 characters a token, images by area; output expected and
    capped. The worst case writes the cached system prompt (1.25x) on every call. `fallback_reserve_usd` is the worst
    case of one fallback attempt at the dearest listed prices: the run keeps that much of the cap in hand."""
    system = "".join(b["text"] for b in params["system"]) if isinstance(params["system"], list) else params["system"]
    rest = json.dumps(params["output_config"]) + "".join(
        b.get("text", "") for b in params["messages"][0]["content"] if b["type"] == "text"
    )
    blocks = [b for b in params["messages"][0]["content"] if b["type"] == "image"]
    images = len(blocks)
    img_tokens = sum(
        image_tokens(*(jpeg_size(base64.standard_b64decode(b["source"]["data"])) or (preview_px, preview_px)))
        for b in blocks
    )
    t_sys, t_rest = _text_tokens(system), _text_tokens(rest) + img_tokens
    tin = t_sys + t_rest
    p = price(cfg, cfg["model"])
    write = cfg.get("cache_write_multiplier", 1.25) if cfg.get("cache_system") else 1.0
    exp_out, max_out = cfg["expected_output_tokens"], cfg["max_tokens"]
    worst_in = (t_sys * write + t_rest) * p["input"]
    dear = {
        "input": max(v["input"] for v in cfg["prices_usd_per_mtok"].values()),
        "output": max(v["output"] for v in cfg["prices_usd_per_mtok"].values()),
    }
    return {
        "input_tokens": tin,
        "image_tokens": img_tokens,
        "images": images,
        "expected_output_tokens": exp_out,
        "max_output_tokens": max_out,
        "expected_usd": (tin * p["input"] + exp_out * p["output"]) / 1e6,
        "max_usd": (worst_in + max_out * p["output"]) / 1e6,
        "fallback_reserve_usd": (tin * write * dear["input"] + max_out * dear["output"]) / 1e6
        if cfg.get("fallbacks")
        else 0.0,
    }


def cost(cfg: dict, model: str, usage: dict) -> float:
    """Dollars for one call from the API's usage: per attempt when `iterations` is given (a fallback is billed at its own
    model's rates), else the top-level counts; cache writes at 1.25x input, cache reads at the cache price."""
    rows = usage.get("iterations") or [usage]
    total = 0.0
    for u in rows:
        p = price(cfg, u.get("model") or model)
        total += (
            u.get("input_tokens", 0) * p["input"]
            + u.get("output_tokens", 0) * p["output"]
            + u.get("cache_creation_input_tokens", 0) * p["input"] * cfg.get("cache_write_multiplier", 1.25)
            + u.get("cache_read_input_tokens", 0) * p["cache_read"]
        )
    return total / 1e6


def record(
    cfg: dict,
    site: dict,
    chips: dict[str, dict],
    facts: str,
    finding: dict,
    key: str,
    as_of: str,
    usage: dict,
    model: str,
    stop_reason: str,
) -> dict:
    """The inferred record (SPEC-UOD 4.1 and 7): the value, `inferred` provenance, an uncalibrated confidence and the basis."""
    return {
        "ama_id": site["ama_id"],
        "finding": finding,
        "provenance": "inferred",
        "calibrated": False,
        "confidence": min(0.9, cfg["confidence_values"][finding["confidence"]]),
        "confidence_grade": finding["confidence"],
        "basis": {
            "kind": "inferred",
            "model": model,
            "prompt_version": cfg["prompt_version"],
            "pipeline": cfg["pipeline"],
            "effort": cfg["effort"],
        },
        "inputs": {
            "images": [
                {
                    "role": r,
                    "chip_id": chips[r]["chip_id"],
                    "preview_sha256": chips[r]["preview_sha256"],
                    "item_id": chips[r]["item_id"],
                    "acquired_at": chips[r]["acquired_at"],
                }
                | (
                    {"source_id": chips[r]["source_id"], "lidar": chips[r]["lidar"]}
                    if chips[r].get("kind") == "terrain"
                    else {}
                )
                | ({"source_id": chips[r]["source_id"]} if chips[r].get("kind") == "aerial" else {})
                for r, _ in ROLES
                if r in chips
            ],
            "facts_sha256": hashlib.sha256(facts.encode()).hexdigest(),
        },
        "analysed_on": as_of,
        "cache_key": key,
        "usage": usage,
        "stop_reason": stop_reason,
    }
