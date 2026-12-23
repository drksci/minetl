"""S3 part A, the cheap path, on a sample of reports: publisher's Word text, PDF text layer, `Report_Main` JSON.

Throwaway: deleted when S6 lands. Prints counts only. Fetched bodies stay as served under `--out` (ignored by git);
a body already there is not fetched again, so a second run times nothing new. It stops at the first request the host
refuses or drops.

    MINETL_RUNTIME=home-imac-01 PYTHONPATH=src python scripts/reader_proof.py \
        --store file://$HOME/minetl-runs/source/store --near <sites.parquet> --reports 20 --pdfs 8
"""

# pyright: reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyarrow and pypdfium2 ship no usable stubs
from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import string
import time
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pypdfium2
import yaml

from minetl.contracts import table_resource, tables_prefix
from minetl.core.arrow import parquet_bytes
from minetl.core.http import FetchConfig
from minetl.producers.docx_text import docx_pages
from minetl.runner.reports import Wanted, page_table, work_list
from minetl.services.http import Client
from minetl.store.files import FsFiles

SOURCE = "au_qld_gsq_reports"
TAIL = 65536  # the ranged probe: the end of a zip, where its directory is


def usable(text: str) -> bool:
    """D102's check of one page: 200 characters, 70% of tokens alphabetic or numeric, under 1% control characters."""
    if len(text) < 200:
        return False
    tokens = text.split()
    words = sum("".join(c for c in t if c not in string.punctuation).isalnum() for t in tokens)
    control = sum(unicodedata.category(c) == "Cc" and c not in "\n\t\r" for c in text)
    return words >= 0.7 * len(tokens) and control < 0.01 * len(text)


class Fetcher:
    """The project's client, with its pauses counted apart from the transfer."""

    def __init__(self, catalog: Path, out: Path) -> None:
        config = FetchConfig.model_validate(yaml.safe_load((catalog / "minetl" / "fetch.yaml").read_text()))
        self.paused = 0.0
        self.http = Client(config=config, runtime=os.environ.get("MINETL_RUNTIME"), sleep=self._sleep)
        self.out = out
        out.mkdir(parents=True, exist_ok=True)

    def _sleep(self, seconds: float) -> None:
        self.paused += seconds
        time.sleep(seconds)

    def get(self, name: str, urls: list[str]) -> tuple[bytes, dict[str, float] | None]:
        """The body, and seconds of pause and transfer when it was fetched now."""
        path = self.out / name
        note = path.with_name(path.name + ".time")
        if path.is_file():
            return path.read_bytes(), json.loads(note.read_text())
        before, start = self.paused, time.monotonic()
        reply = self.http.get(urls[0], alternates=urls[1:], max_bytes=self.http.config.max_bytes)
        paused = self.paused - before
        times = {"pause": paused, "transfer": time.monotonic() - start - paused}
        path.write_bytes(reply.body)
        note.write_text(json.dumps(times))
        return reply.body, times


def docx_facts(body: bytes) -> dict[str, int]:
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        infos = z.infolist()
        xml = z.read("word/document.xml")
        text_part = z.getinfo("word/document.xml").compress_size
    media = sum(i.compress_size for i in infos if i.filename.startswith("word/media/"))
    directory = sum(46 + len(i.filename) + len(i.extra) for i in infos) + 22
    return {
        "media": media,
        "xml": text_part,
        "ranged": text_part + directory,
        "tables": xml.count(b"<w:tbl>"),
        "headings": xml.count(b'<w:pStyle w:val="Heading'),
    }


def pdf_facts(body: bytes) -> tuple[int, int]:
    """Pages, and pages of the first five that have a usable text layer."""
    pdf = pypdfium2.PdfDocument(body)
    texts = [pdf[n].get_textpage().get_text_range() for n in range(min(5, len(pdf)))]
    return len(pdf), sum(usable(t) for t in texts)


def files_of(store_root: str, report_ids: set[str]) -> dict[str, list[dict[str, Any]]]:
    store = FsFiles(store_root)
    paths: dict[str, list[str]] = {}
    for path in asyncio.run(store.list(tables_prefix(SOURCE))):
        if path.endswith(".parquet"):
            paths.setdefault(table_resource(path), []).append(str(store.local_path(path)))
    docs = pa.concat_tables([pq.read_table(p, columns=["urn", "native_id"]) for p in paths["documents"]])
    urns = {r["urn"]: r["native_id"] for r in docs.to_pylist() if r["native_id"] in report_ids}
    out: dict[str, list[dict[str, Any]]] = {}
    for path in paths["document_files"]:
        table = pq.read_table(path, columns=["document_urn", "name", "format", "size_bytes", "urls"])
        table = table.filter(pc.field("document_urn").isin(list(urns)))
        for row in table.to_pylist():
            out.setdefault(urns[row["document_urn"]], []).append(row)
    return out


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--store", required=True)
    args.add_argument("--near", type=Path, required=True)
    args.add_argument("--catalog", type=Path, default=Path("catalog"))
    args.add_argument("--out", type=Path, default=Path("out/s3a"))
    args.add_argument("--reports", type=int, default=20)
    args.add_argument("--pdfs", type=int, default=8)
    opt = args.parse_args()

    listed = asyncio.run(work_list(FsFiles(opt.store), SOURCE, [opt.near]))
    near = [w for w in listed if w.score_km <= 5]
    sizes = sorted(w.size_bytes or 0 for w in near)
    print(
        f"near_files={len(near)} near_reports={len({w.report_id for w in near})} declared_bytes={sum(sizes)} "
        f"median_bytes={sizes[len(sizes) // 2]} load={os.getloadavg()[0]:.1f}"
    )
    sample: list[Wanted] = [near[int((n + 0.5) * len(near) / opt.reports)] for n in range(opt.reports)]
    fetch = Fetcher(opt.catalog, opt.out)

    rows: list[dict[str, Any]] = []
    for wanted in sample:
        body, times = fetch.get(f"{wanted.file_id}.docx", list(wanted.urls))
        start = time.perf_counter()
        table = page_table(SOURCE, None, wanted, wanted.urls[0], body, None, "")
        read = time.perf_counter() - start
        pages = docx_pages(body)  # again, untimed, for the counts below
        start = time.perf_counter()
        written = parquet_bytes(table, {})
        (opt.out / f"{wanted.file_id}.parquet").write_bytes(written)
        write = time.perf_counter() - start
        numbered = [t for p, t in pages if p is not None]
        rows.append(
            {
                "report_id": wanted.report_id,
                "file_id": wanted.file_id,
                "bytes": len(body),
                "declared": wanted.size_bytes,
                "read": read,
                "write": write,
                **(times or {}),
                "pages": len(numbered),
                "usable": sum(usable(t) for t in numbered),
                "unpaged": int(not numbered),
                "unpaged_usable": int(not numbered and usable(pages[0][1] if pages else "")),
                "chars": sum(len(t) for _, t in pages),
                "text_bytes": sum(len(t.encode()) for _, t in pages),
                "parquet": len(written),
                **docx_facts(body),
            }
        )
    total = {k: sum(r[k] for r in rows) for k in rows[0] if k not in ("report_id", "file_id")}
    print(f"docx n={len(rows)} load={os.getloadavg()[0]:.1f}")
    for key, value in total.items():
        print(f"  {key}={value:.3f}" if isinstance(value, float) else f"  {key}={value}")
    print(
        f"  with_tables={sum(r['tables'] > 0 for r in rows)} with_headings={sum(r['headings'] > 0 for r in rows)} "
        f"size_matches_declared={sum(r['bytes'] == r['declared'] for r in rows)}"
    )

    big = max(sample, key=lambda w: w.size_bytes or 0)
    size = next(r["bytes"] for r in rows if r["file_id"] == big.file_id)
    if not (opt.out / "range.json").is_file():
        before, start = fetch.paused, time.monotonic()
        reply = fetch.http.get(big.urls[0], byte_range=(max(0, size - TAIL), size - 1))
        same = reply.body == (opt.out / f"{big.file_id}.docx").read_bytes()[-len(reply.body) :]
        (opt.out / "range.json").write_text(
            json.dumps(
                {
                    "status": reply.status,
                    "bytes": len(reply.body),
                    "same_as_whole": same,
                    "seconds": time.monotonic() - start - (fetch.paused - before),
                }
            )
        )
    print("range", (opt.out / "range.json").read_text())

    files = files_of(opt.store, {w.report_id for w in sample})
    pairs: list[dict[str, Any]] = []
    for row in rows:
        if len(pairs) == opt.pdfs:
            break
        pdfs = [f for f in files[row["report_id"]] if f["format"] == "pdf" and f["urls"]]
        if not pdfs:
            continue
        main_pdf = max(pdfs, key=lambda f: f["size_bytes"] or 0)
        if (main_pdf["size_bytes"] or 0) > 30_000_000:
            continue
        body, _ = fetch.get(f"{row['report_id']}.pdf", main_pdf["urls"])
        count, layer = pdf_facts(body)
        pairs.append(
            {
                "report_id": row["report_id"],
                "file_id": row["file_id"],
                "pdf_files": len(pdfs),
                "pdf_pages": count,
                "layer": layer,
                "docx_pages": row["pages"],
                "pdf_bytes": len(body),
            }
        )
    (opt.out / "pairs.json").write_text(json.dumps(pairs))
    for n, p in enumerate(pairs):
        print(
            f"pdf {n}: files={p['pdf_files']} pages={p['pdf_pages']} docx_text_pages={p['docx_pages']} "
            f"first5_with_text_layer={p['layer']} bytes={p['pdf_bytes']}"
        )

    keys: set[str] = set()
    jsons = 0
    for row in rows[:: max(1, len(rows) // 5)][:5]:
        found = [f for f in files[row["report_id"]] if (f["name"] or "").startswith("Report_Main")]
        if found:
            body, _ = fetch.get(f"{row['report_id']}.json", found[0]["urls"])
            data = json.loads(body)
            keys.update(data if isinstance(data, dict) else ["<list>"])
            jsons += 1
    print(f"report_main n={jsons} top_keys={sorted(keys)}")
    print("requests", {h: tuple(s) for h, s in fetch.http.stats().items()})


if __name__ == "__main__":
    main()
