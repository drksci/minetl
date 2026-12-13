"""Licence bibliography: catalogue -> docs/LICENCES.md and data/gold/sources.json.

    python -m ama.licences          # rewrite both files
    python -m ama.licences --check  # exit 1 if either is stale (used by tests)

The catalogue is the single source of truth. The UI reads sources.json; people read
LICENCES.md. Neither is edited by hand.
"""
from __future__ import annotations

import json
import sys

from . import config

FIELDS = (
    "title", "publisher", "country", "admin1", "priority", "url", "kind", "cadence", "licence", "licence_url",
    "licence_evidence", "licence_statement", "licence_statement_url", "licence_checked", "licence_conditions",
    "attribution", "redistribute",
)


def sources_json() -> str:
    out = {}
    for sid, src in sorted(config.sources().items()):
        entry = {k: (str(src[k]) if k == "licence_checked" else src[k]) for k in FIELDS if k in src}
        m = config.manifest(sid)
        if m:
            entry.update(rows=m["rows"], sites=m["sites"], content_sha256=m["content_sha256"], fetched_at=m.get("fetched_at"))
        mapping = config.mapping(sid)
        entry["status_map"] = mapping.get("maps", {}).get("status", {})
        out[sid] = entry
    return json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def licences_md() -> str:
    lines = [
        "# Licences and sources",
        "",
        "Generated from `catalog/sources/` by `python -m ama.licences`. Do not edit.",
        "",
        "Each record in this dataset carries the id and licence of the source it came from.",
        "Upstream terms govern upstream data; see `LICENSE-DATA`. This is a reading of",
        "published terms, not legal advice.",
        "",
    ]
    for sid, src in sorted(config.sources().items(), key=lambda kv: kv[1]["priority"]):
        lines += [
            f"## {src['title']}",
            "",
            f"- Source id: `{sid}`",
            f"- Publisher: {src['publisher']}",
            f"- Endpoint: {src['url']} ({src['kind']})",
            f"- Licence: [{src['licence']}]({src['licence_url']}); conditions: {', '.join(src['licence_conditions'])}",
            f"- Licence reading: **{src['licence_evidence']}**, checked {src['licence_checked']}. {src['licence_statement']} ({src['licence_statement_url']})",
            f"- Required attribution: {src['attribution']}",
            f"- Committed to this repository: {'yes' if src['redistribute'] else 'no (fetch on demand only)'}",
            "",
        ]
    return "\n".join(lines)


TARGETS = (
    (config.ROOT / "docs" / "LICENCES.md", licences_md),
    (config.DATA / "gold" / "sources.json", sources_json),
)


def main() -> int:
    check = "--check" in sys.argv
    stale = []
    for path, gen in TARGETS:
        body = gen()
        if not path.exists() or path.read_text() != body:
            stale.append(path.name)
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body)
    print(f"licences: {'stale' if check else 'wrote'}={stale}")
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
