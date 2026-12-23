"""What a run reads from the catalogue, loaded once per run."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, cast

import yaml

from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.sources.catalogue import SourceEntry, load_entry
from minetl.sources.crosswalk import Vocabularies

_UNNAMED = re.compile(r"unknown|unclear|confirm|per[ -](item|dataset)", re.I)


def names_licence(licence: str | None) -> bool:
    """Whether an entry's licence is one named licence, not a blank or a note that it is still to be found."""
    return bool(licence) and not _UNNAMED.search(licence or "")


def licence_id(licence: str | None) -> str:
    """The licence a row or file carries: the recorded one, else the token for none stated."""
    return str(licence) if names_licence(licence) else NOT_STATED_LICENCE


def licence_label(licence: str | None) -> str:
    """The licence as a card shows it."""
    return str(licence) if names_licence(licence) else "not stated"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class SourcePlan:
    entry: SourceEntry
    licence: str
    mapping_file: Path | None

    @cached_property
    def mapping(self) -> dict[str, Any]:
        if self.mapping_file is None:
            raise ValueError(f"{self.entry.source_id} has no mapping")
        return cast("dict[str, Any]", yaml.safe_load(self.mapping_file.read_text()))

    @cached_property
    def mapping_sha256(self) -> str:
        if self.mapping_file is None:
            raise ValueError(f"{self.entry.source_id} has no mapping")
        return _sha(self.mapping_file)


class Catalogue:
    """The parsed catalogue of one run. Everything is read at most once."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._sources: dict[str, SourcePlan] = {}
        self._files: dict[Path, dict[str, Any]] = {}

    @cached_property
    def vocabs(self) -> Vocabularies:
        return Vocabularies(self.root)

    def raw_entry(self, source_id: str) -> dict[str, Any]:
        """The entry as written, unvalidated; empty when there is none. The id's first part names the country file."""
        path = self.root / "sources" / f"{source_id.split('_', 1)[0]}.yaml"
        if path not in self._files:
            text = path.read_text() if path.is_file() else ""
            self._files[path] = cast("dict[str, Any]", yaml.load(text, Loader=yaml.CSafeLoader) or {})
        found = self._files[path].get(source_id)
        return cast("dict[str, Any]", found) if isinstance(found, dict) else {}

    def _licence(self, source_id: str) -> str:
        """The entry's SPDX id, or the none-stated token."""
        licence = self.raw_entry(source_id).get("licence")
        return licence_id(str(licence) if licence else None)

    @cached_property
    def shared_sha256(self) -> str:
        """The ontology and every crosswalk: what any statement's terms and values depend on."""
        files = sorted((self.root / "ontology").glob("*.yaml")) + sorted((self.root / "crosswalks").glob("*.sssom.tsv"))
        text = "".join(f"{f.relative_to(self.root)}={_sha(f)}\n" for f in files)
        return hashlib.sha256(text.encode()).hexdigest()

    def source(self, source_id: str) -> SourcePlan:
        if source_id not in self._sources:
            entry = load_entry(self.root, source_id)
            stem = entry.mapping or source_id
            mfile = self.root / "mappings" / (stem if stem.endswith(".yaml") else f"{stem}.yaml")
            self._sources[source_id] = SourcePlan(entry, self._licence(source_id), mfile if mfile.is_file() else None)
        return self._sources[source_id]
