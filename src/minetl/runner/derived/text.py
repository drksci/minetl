"""The steps of `read_text` and `chunk_text`: a step a part of the report collection, then a step a part of
`document`. What each reads is named in `catalog/minetl/rebuild/document.yaml`; a catalogue without that file has no
documents.

A file fetched again is in a later part of the collection. A part is built without the files a later part holds, so an
id is one row of its facet; their ids are in the part's input hash, so only a part that held one is built again.

A part's text is large, so the steps of one producer load and compute one at a time: memory is one part's, however
many parts there are.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import pyarrow as pa
import pyarrow.compute as pc
import yaml
from pydantic import BaseModel, ConfigDict

from minetl.contracts import input_hash
from minetl.engine.app import Step
from minetl.producers.chunk import CHUNK_TEXT, bert_tokenizer, chunk_text
from minetl.producers.text import FILE_COLUMNS, READ_TEXT, RECORD_COLUMNS, Reports, Usability, read_text, reports

if TYPE_CHECKING:
    from minetl.runner.derived import Reader

SETTINGS = ("minetl", "rebuild", "document.yaml")
FETCHED = b"minetl.fetched_at"  # `runner.run.META_FETCHED`, which this module is imported by
WORD_COLUMNS = ("file_id", "word_page", "text", "text_missing", "sha256")


class _Section(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class UsabilitySettings(_Section):
    min_characters: int
    min_word_share: float
    max_control_share: float
    min_usable_sections: float


class TokenizerSettings(_Section):
    name: str
    file: str  # beside `document.yaml`
    sha256: str
    licence: str
    url: str  # where the file was taken from, once


class ChunkSettings(_Section):
    target_tokens: int
    tokenizer: TokenizerSettings


class Settings(_Section):
    collections: list[str]  # the sources of kind `ckan_files` whose `ocr_text` is read
    usability: UsabilitySettings
    chunk: ChunkSettings


def _settings(root: Path) -> Settings | None:
    path = root.joinpath(*SETTINGS)
    return Settings.model_validate(yaml.safe_load(path.read_text())) if path.is_file() else None


def _part(path: str) -> int:
    return int(path.rsplit("/part-", 1)[1].split(".", 1)[0])


def _one_at_a_time(
    gate: asyncio.Semaphore,
    load: Callable[[], Awaitable[Any]],
    compute: Callable[[Any], Mapping[str, pa.Table]],
) -> tuple[Callable[[], Awaitable[Any]], Callable[[Any], Mapping[str, pa.Table]]]:
    """`load` and `compute` of a step that holds `gate` from the first read to the last row. The engine calls
    `compute` in a thread, after a `load` that succeeded."""

    async def held_load() -> tuple[Any, asyncio.AbstractEventLoop]:
        await gate.acquire()
        try:
            return await load(), asyncio.get_running_loop()
        except BaseException:
            gate.release()
            raise

    def held_compute(read: tuple[Any, asyncio.AbstractEventLoop]) -> Mapping[str, pa.Table]:
        data, loop = read
        try:
            return compute(data)
        finally:
            loop.call_soon_threadsafe(gate.release)

    return held_load, held_compute


async def document_steps(reader: Reader) -> Sequence[Step]:
    settings = _settings(reader.catalogue.root)
    if settings is None:
        return []
    gate = asyncio.Semaphore(1)
    steps: list[Step] = []
    for collection in settings.collections:
        words = {_part(p): p for p in await reader.tables(collection, "ocr_text")}
        mains = {_part(p): p for p in await reader.tables(collection, "report_main")}
        if words or mains:
            steps += await _collection_steps(reader, settings, collection, words, mains, gate)
    return steps


async def _collection_steps(
    reader: Reader,
    settings: Settings,
    collection: str,
    words: Mapping[int, str],
    mains: Mapping[int, str],
    gate: asyncio.Semaphore,
) -> list[Step]:
    plan = reader.catalogue.source(collection)
    listing = str(plan.entry.options["from"])
    publisher = str(reader.catalogue.raw_entry(listing)["publisher"])
    records = await reader.tables(listing, "documents")
    files = await reader.tables(listing, "document_files")
    listed = {p: await reader.content(p) for p in (*records, *files)}
    rules = Usability(**settings.usability.model_dump())
    params = {
        "usability": settings.usability.model_dump(),
        "licence": plan.licence,
        "publisher": publisher,
        "from": listing,
    }
    cache: list[Reports] = []  # the listing is read once, and only when a part must be read

    async def read_listing() -> Reports:
        if not cache:
            if not records or not files:
                raise ValueError(f"{collection} has files and {listing} has no tables to say what they are")
            cache.append(
                reports(
                    [await reader.table(p, RECORD_COLUMNS) for p in records],
                    [await reader.table(p, FILE_COLUMNS) for p in files],
                )
            )
        return cache[0]

    holds: dict[int, set[str]] = {}  # part -> the ids of its files
    for part, path in words.items():
        holds[part] = set()
        for found in (path, mains.get(part)):
            if found:
                holds[part].update(cast("list[str]", (await reader.table(found, ["file_id"]))["file_id"].to_pylist()))

    async def step(part: int) -> Step:
        later = set[str]().union(*(ids for n, ids in holds.items() if n > part))
        superseded = sorted(holds[part] & later)
        read = dict(listed)
        for found in (words, mains):
            if part in found:
                read[found[part]] = await reader.content(found[part])

        async def load() -> tuple[pa.Table, list[str], Reports]:
            text = await reader.table(words[part], WORD_COLUMNS)
            ids = (await reader.table(mains[part], ["file_id"]))["file_id"].to_pylist() if part in mains else []
            return text, cast("list[str]", ids), await read_listing()

        def compute(loaded: tuple[pa.Table, list[str], Reports]) -> Mapping[str, pa.Table]:
            text, ids, known = loaded
            fetched = (text.schema.metadata or {}).get(FETCHED)
            if superseded:
                text = text.filter(pc.invert(pc.is_in(text["file_id"], value_set=pa.array(superseded, pa.string()))))
                ids = sorted(set(ids) - set(superseded))
            return read_text(
                text,
                ids,
                known,
                publisher=publisher,
                rules=rules,
                accessed_at=datetime.fromisoformat(fetched.decode()) if fetched else None,
            )

        held_load, held_compute = _one_at_a_time(gate, load, compute)
        return Step(
            producer=READ_TEXT,
            partition=collection,
            input_hash=input_hash(read, {**params, "superseded": superseded}),
            load=held_load,
            compute=held_compute,
            source=collection,
            licence=plan.licence,
            part=part,
        )

    return [await step(part) for part in sorted(words)]


async def chunk_steps(reader: Reader) -> Sequence[Step]:
    settings = _settings(reader.catalogue.root)
    if settings is None or not (found := await reader.facet("document")):
        return []
    chunk = settings.chunk
    vocabulary = reader.catalogue.root.joinpath(*SETTINGS[:-1], chunk.tokenizer.file).read_bytes()
    if hashlib.sha256(vocabulary).hexdigest() != chunk.tokenizer.sha256:
        raise ValueError(f"{chunk.tokenizer.file} is not the tokenizer file document.yaml names")
    tokenizer = bert_tokenizer(vocabulary.decode())
    gate = asyncio.Semaphore(1)

    async def step(partition: str, path: str) -> Step:
        licence = reader.catalogue.source(partition).licence

        async def load() -> pa.Table:
            return await reader.table(path, ["id", "text", "word_pages"])

        def compute(documents: pa.Table) -> Mapping[str, pa.Table]:
            return chunk_text(documents, tokenizer, name=chunk.tokenizer.name, target_tokens=chunk.target_tokens)

        held_load, held_compute = _one_at_a_time(gate, load, compute)
        params = {"target_tokens": chunk.target_tokens, "tokenizer": chunk.tokenizer.sha256, "licence": licence}
        return Step(
            producer=CHUNK_TEXT,
            partition=partition,
            input_hash=input_hash({path: await reader.content(path)}, params),
            load=held_load,
            compute=held_compute,
            source=partition,
            licence=licence,
            part=_part(path),
        )

    return [await step(partition, path) for partition, paths in sorted(found.items()) for path in paths]
