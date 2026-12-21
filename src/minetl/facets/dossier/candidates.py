"""`rule:document_candidates`: every document a site's links point at, with what its catalogue says about it.

The cheap, procedural half of document triage, for any site: the links (`discovery/*_links`) are joined to the
document catalogues (`documents`, `document_files`) by the publisher's own reference, rewritten by `key_formats`
(a regular expression on `record_id` and a template for the catalogue's `native_id`: `CR 15690` -> `cr015690`).
With `title_match`, a catalogue record whose title carries the site's
name (its distinctive words, stopwords removed) is a candidate too, `link_method: title_phrase` at level `group` (a
name can be shared; the triage judges), so a report the database lists under a mistyped number is still found.
A reference with no catalogue record stays a candidate, marked `in_catalogue: false` (a book, a journal paper, an
unpublished file), so a reader sees the whole bibliography and a model can still judge it from its title.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

NOTES_CHARS = 600


def _uses(p: Mapping[str, Any]) -> list[str]:
    return ["sites", *cast("list[str]", p["links"]), str(p["documents"]), str(p["files"])]


@executor("rule", "document_candidates", uses=_uses)
def document_candidates(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    sites = {str(r["site_id"]) for r in inputs["sites"].to_pylist()}
    formats = cast("Mapping[str, Mapping[str, str]]", p.get("key_formats") or {})
    docs = {str(r["native_id"]).lower(): r for r in inputs[str(p["documents"])].to_pylist()}
    files: dict[str, list[dict[str, Any]]] = {}
    for f in inputs[str(p["files"])].to_pylist():
        files.setdefault(str(f["document_urn"]), []).append(f)
    cols: dict[str, list[Any]] = {
        c: []
        for c in (
            "site_id", "document_id", "record_kind", "record_id", "title", "notes", "date", "link_method",
            "link_level", "confidence", "in_catalogue", "is_open", "n_files", "files", "url",
        )
    }  # fmt: skip
    seen: set[tuple[str, str]] = set()
    links_in = [inputs[name].to_pylist() for name in cast("list[str]", p["links"])]
    match = cast("Mapping[str, Any] | None", p.get("title_match"))
    if match is not None:
        links_in.append(_title_links(inputs["sites"].to_pylist(), docs, match))
    for rows in links_in:
        for link in rows:
            site_id = str(link["site_id"])
            if site_id not in sites:
                continue
            record_id = str(link["record_id"])
            native = None
            fmt = formats.get(str(link["record_kind"]))
            if fmt is not None:
                m = re.match(fmt["pattern"], record_id, re.IGNORECASE)
                if m:
                    native = fmt["native_id"].format(*m.groups()).lower()
            elif record_id.lower() in docs:
                native = record_id.lower()
            doc = docs.get(native) if native else None
            document_id = str(doc["urn"]) if doc else f"ref:{link['source_id']}:{record_id}"
            if (site_id, document_id) in seen:
                continue
            seen.add((site_id, document_id))
            listed = sorted(files.get(document_id, []), key=lambda f: str(f["file_id"]))
            date = doc and (doc.get("end_date") or doc.get("start_date") or doc.get("open_file_date"))
            row = {
                "site_id": site_id,
                "document_id": document_id,
                "record_kind": link["record_kind"],
                "record_id": record_id,
                "title": (doc or {}).get("title") or link.get("title"),
                "notes": ((doc or {}).get("notes") or "")[:NOTES_CHARS] or None,
                "date": str(date) if date else None,
                "link_method": link["link_method"],
                "link_level": link["link_level"],
                "confidence": link["confidence"],
                "in_catalogue": doc is not None,
                "is_open": bool(doc.get("is_open")) if doc else False,
                "n_files": len(listed),
                "files": [
                    f"{f['urn']} | {f['name']} | {f.get('format') or ''} | {f.get('size_bytes') or ''}" for f in listed
                ],
                "url": (doc or {}).get("landing_url") or link.get("url"),
            }
            for c in cols:
                cols[c].append(row[c])
    return pa.Table.from_pydict(cols)


def _title_links(
    sites: list[dict[str, Any]], docs: Mapping[str, Mapping[str, Any]], match: Mapping[str, Any]
) -> list[dict[str, Any]]:
    stop = {str(w).lower() for w in cast("list[str]", match.get("stopwords") or [])}
    min_chars = int(match.get("min_chars") or 5)
    out: list[dict[str, Any]] = []
    for site in sites:
        words = [w for w in re.findall(r"[a-z0-9']+", str(site.get("name") or "").lower()) if w not in stop]
        phrase = " ".join(words)
        if len(phrase) < min_chars:
            continue
        pattern = re.compile(r"\b" + r"\W+".join(map(re.escape, words)) + r"\b", re.IGNORECASE)
        for native, doc in docs.items():
            if pattern.search(str(doc.get("title") or "")):
                out.append({"site_id": site["site_id"], "source_id": doc.get("source_id"), "record_kind": "report",
                            "record_id": native, "title": doc.get("title"), "url": doc.get("landing_url"),
                            "link_method": "title_phrase", "link_level": "group",
                            "confidence": float(match.get("confidence") or 0.5)})  # fmt: skip
    return out
