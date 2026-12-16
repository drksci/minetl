"""Send each imaged site's chips and record facts to Claude and keep the answer as an inferred record.

    uv run --group imagery --group analyse python scripts/imagery_analyse.py --selection qld-tsv-cooktown \
        --as-of 2026-12-16 [--dry-run] [--max-sites N] [--max-usd X]

The only code in the repository that calls the Claude API (SPEC section 13 keeps LLM calls out of src/ama; D15 allows
a hand-run proposer under a spend cap). Run from .github/workflows/imagery.yml on manual dispatch, never on a schedule.

- Cached: a site whose (images, prompt version, model) already has an answer in analysis.jsonl is not sent again.
- Capped: at most --max-sites calls (default from catalog/imagery/analysis.yaml) and never a call whose worst case
  (its input plus max_tokens of output) would take the run past --max-usd (default AMA_LLM_MAX_USD, else the config's).
- --dry-run builds every request, prints the estimate and writes nothing; it never creates a client or reads a key.
- The key is read by the SDK from ANTHROPIC_API_KEY, which only the workflow sets (an Actions secret).
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ama.imagery import analysis as an
from ama.imagery import capture as cap
from ama.imagery import select as sel


def load(selection: str, root: pathlib.Path):
    chips: dict[str, dict] = {}
    for r in cap._jsonl(root / "chips.jsonl"):
        chips.setdefault(r["ama_id"], {})[r["selection"]] = r
    done = {r["cache_key"]: r for r in cap._jsonl(root / "analysis.jsonl")}
    return chips, done


def run(selection: str, as_of: str, dry_run: bool, max_sites: int | None, max_usd: float | None, client=None,
        out=print, root: pathlib.Path | None = None) -> dict:
    cfg = an.load_config()
    chip_cfg = cap.load_config()["chip"]
    root = root or cap.OUT / selection
    s = sel.load_selection(selection)
    sites = [r for r in sel.read(selection)]
    chips, done = load(selection, root)
    max_sites = cfg["caps"]["max_sites"] if max_sites is None else max_sites
    max_usd = float(os.environ.get("AMA_LLM_MAX_USD", cfg["caps"]["max_usd"])) if max_usd is None else max_usd
    facts = an.site_facts([x["ama_id"] for x in sites if x["ama_id"] in chips], s["admin1"], s["country"])
    stats = {"sites": len(sites), "with_chips": 0, "cached": 0, "to_send": 0, "sent": 0, "refused": 0, "invalid": 0,
             "skipped_cap": 0, "errors": 0, "estimate_usd": 0.0, "estimate_max_usd": 0.0, "spent_usd": 0.0, "input_tokens": 0, "output_tokens": 0}
    records = dict(done)
    for site in sites:
        mine = chips.get(site["ama_id"])
        if not mine or "current" not in mine:
            continue   # nothing recent to read: no call
        stats["with_chips"] += 1
        key = an.cache_key(cfg["model"], cfg["prompt_version"], list(mine.values()))
        if key in done:
            stats["cached"] += 1
            continue
        previews = {role: (root / c["preview"]).read_bytes() for role, c in mine.items()}
        ft = an.facts_text(facts.get(site["ama_id"], {"name": site["name"]}))
        params = an.request(cfg, site, mine, previews, ft)
        est = an.estimate(cfg, params, chip_cfg["preview_px"])
        if stats["to_send"] >= max_sites or stats["estimate_max_usd"] + est["max_usd"] > max_usd:
            stats["skipped_cap"] += 1
            continue
        stats["to_send"] += 1
        stats["estimate_usd"] += est["expected_usd"]
        stats["estimate_max_usd"] += est["max_usd"]
        if dry_run:
            continue
        if client is None:
            import anthropic
            client = anthropic.Anthropic()
        try:
            msg = client.messages.create(**params)
        except Exception as e:  # noqa: BLE001 -- an API or network error (the SDK has already retried): stop, keep what is answered
            stats["errors"] += 1
            out(f"  stopped at {site['ama_id']}: {type(e).__name__}: {str(e)[:200]}")
            break
        usage = {"input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens}
        stats["sent"] += 1
        stats["input_tokens"] += usage["input_tokens"]
        stats["output_tokens"] += usage["output_tokens"]
        stats["spent_usd"] += an.cost(cfg, cfg["model"], usage)
        if msg.stop_reason == "refusal":
            stats["refused"] += 1
            continue
        text = next((b.text for b in msg.content if b.type == "text"), "")
        try:
            finding = json.loads(text)
        except json.JSONDecodeError:
            finding = None
        if finding is None or an.validate(finding, an.inline_schema(cfg["schema"])):
            stats["invalid"] += 1
            continue
        records[key] = an.record(cfg, site, mine, ft, finding, key, as_of, usage, msg.model, msg.stop_reason)
        cap._write_jsonl(root / "analysis.jsonl", sorted(records.values(), key=lambda r: (r["ama_id"], r["cache_key"])))
    for k in ("estimate_usd", "estimate_max_usd", "spent_usd"):
        stats[k] = round(stats[k], 4)
    out(f"imagery analysis {selection} ({cfg['model']}, prompt {cfg['prompt_version']}, effort {cfg['effort']}"
        f"{', DRY RUN: no call made' if dry_run else ''})")
    out(f"  {stats['with_chips']} sites with a recent chip; {stats['cached']} already answered (cached, no cost); "
        f"{stats['to_send']} to send; {stats['skipped_cap']} held back by the caps ({max_sites} sites, ${max_usd:.2f})")
    out(f"  estimate for those sent: ${stats['estimate_usd']:.4f} expected, ${stats['estimate_max_usd']:.4f} at most")
    if not dry_run:
        out(f"  sent {stats['sent']}; refused {stats['refused']}; invalid answers {stats['invalid']}; "
            f"errors {stats['errors']}; {stats['input_tokens']:,} input and {stats['output_tokens']:,} output tokens; ${stats['spent_usd']:.4f} spent")
        (root / "analysis_run.json").write_text(json.dumps({"as_of": as_of, "model": cfg["model"], "prompt_version": cfg["prompt_version"],
                                                            **stats}, indent=1, sort_keys=True) + "\n")
    return stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--selection", default="qld-tsv-cooktown")
    ap.add_argument("--as-of", required=True, help="YYYY-MM-DD, recorded as the date of each reading")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-sites", type=int, default=None)
    ap.add_argument("--max-usd", type=float, default=None)
    a = ap.parse_args(argv)
    run(a.selection, a.as_of, a.dry_run, a.max_sites, a.max_usd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
