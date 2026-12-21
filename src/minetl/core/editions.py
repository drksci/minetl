"""An edition: the unit of publication, a manifest naming immutable files (D94, D117).

Pure functions here assign edition ids, compute the difference between two editions and the data
version from it (ARCHITECTURE section 12), and derive the content id that tells a Job "nothing changed".
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from minetl.core.canon import digest
from minetl.core.ids import EDITION_RE, Urn

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
FIRST_DATA_VERSION = "1.0.0"
LAYOUT_VERSION = 1


class ColumnEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    type: str


class FileEntry(BaseModel):
    """One data file of a table, in one repository. Generated files (cards, README) are not listed."""

    model_config = ConfigDict(frozen=True)

    table: Urn
    repo: str  # Hub repository id, e.g. drksci/minetl
    path: str
    sha256: str
    schema_version: str
    size: int = 0
    rows: int | None = None
    columns: tuple[ColumnEntry, ...] = ()

    @field_validator("sha256")
    @classmethod
    def _hex(cls, value: str) -> str:
        if not _SHA256_RE.match(value):
            raise ValueError("sha256 must be 64 lower-case hex digits")
        return value


class TableChange(BaseModel):
    """How one table differs from the previous edition. Row counts are net; a row-level diff needs the
    tables themselves and is left to the registry slice (S1.4)."""

    model_config = ConfigDict(frozen=True)

    table: Urn
    change: Literal["added", "removed", "changed"]
    rows_before: int | None = None
    rows_after: int | None = None
    columns_added: tuple[str, ...] = ()
    columns_removed: tuple[str, ...] = ()
    columns_retyped: tuple[str, ...] = ()


class EditionDiff(BaseModel):
    model_config = ConfigDict(frozen=True)

    previous: str | None = None  # edition id; None for the first edition
    tables: tuple[TableChange, ...] = ()
    sources_added: tuple[str, ...] = ()
    sources_removed: tuple[str, ...] = ()
    sources_changed: tuple[str, ...] = ()  # catalogue entry hash differs
    catalogue_version: tuple[str, str] | None = None  # (before, after) when it moved
    ontology_version: tuple[str, str] | None = None
    policy_changed: bool = False
    withheld_added: tuple[Urn, ...] = ()
    withheld_removed: tuple[Urn, ...] = ()

    @property
    def breaking(self) -> bool:
        """A table removed, or a column removed or retyped: MAJOR."""
        return any(t.change == "removed" or t.columns_removed or t.columns_retyped for t in self.tables)

    @property
    def additive(self) -> bool:
        """A source, table or column added: MINOR."""
        return bool(self.sources_added) or any(t.change == "added" or t.columns_added for t in self.tables)


class EditionManifest(BaseModel):
    """Everything a reader needs to rebuild what was published, pinned by hash and version."""

    model_config = ConfigDict(frozen=True)

    edition: str
    created_at: datetime
    catalogue_version: str
    code_version: str
    files: tuple[FileEntry, ...] = Field(default=())
    previous: str | None = None
    held: bool = False
    held_reason: str | None = None
    layout_version: int = LAYOUT_VERSION
    data_version: str = FIRST_DATA_VERSION
    content_id: str = ""
    ontology_version: str = ""
    policy_sha256: str = ""
    cards_version: str = ""  # the card generator's version: a changed README or card layout is a new edition
    libraries: dict[str, str] = Field(default_factory=dict)
    run: Urn | None = None
    sources: dict[str, str] = Field(default_factory=dict)  # machine id -> catalogue entry hash
    withheld: tuple[Urn, ...] = ()  # tables the gate kept out of this edition
    commits: dict[str, str] = Field(default_factory=dict)  # repo id -> commit; filled once committed
    changes: EditionDiff = Field(default_factory=EditionDiff)

    @field_validator("edition")
    @classmethod
    def _edition_id(cls, value: str) -> str:
        if not EDITION_RE.match(value):
            raise ValueError("edition id must be <yyyy-mm-dd>.<n>")
        return value

    @field_validator("created_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(None):
            raise ValueError("created_at must be a UTC datetime")
        return value

    @field_validator("data_version")
    @classmethod
    def _version(cls, value: str) -> str:
        if not _VERSION_RE.match(value):
            raise ValueError("data_version must be MAJOR.MINOR.PATCH")
        return value

    @property
    def urn(self) -> Urn:
        return Urn.parse(f"urn:minetl:edition:{self.edition}")

    @property
    def rows(self) -> int:
        return sum(f.rows or 0 for f in self.files)


class EditionPointer(BaseModel):
    """`editions/current.json`: the one mutable file, a few hundred bytes (DELIVERY DL2). It names the edition, the
    commit of every repository that carries it, and the hash of the immutable manifest `editions/<id>.json`, which
    lists every file with its path, size and sha256. A reader fetches the pointer, then the manifest by that hash."""

    model_config = ConfigDict(frozen=True)

    edition: str
    created_at: datetime
    data_version: str
    content_id: str
    manifest_sha256: str
    commits: dict[str, str]  # repo id -> commit sha

    @field_validator("edition")
    @classmethod
    def _edition_id(cls, value: str) -> str:
        if not EDITION_RE.match(value):
            raise ValueError("edition id must be <yyyy-mm-dd>.<n>")
        return value


def pointer_of(manifest: EditionManifest, manifest_sha256: str) -> EditionPointer:
    return EditionPointer(
        edition=manifest.edition,
        created_at=manifest.created_at,
        data_version=manifest.data_version,
        content_id=manifest.content_id,
        manifest_sha256=manifest_sha256,
        commits=dict(manifest.commits),
    )


# ---------------------------------------------------------------------------------------------------
# Ids
# ---------------------------------------------------------------------------------------------------


def next_edition_id(day: date, taken: Iterable[str]) -> str:
    """`<yyyy-mm-dd>.<n>`, n from 1 within the UTC day, above every id in `taken` (editions, held ones too)."""
    prefix = f"{day.isoformat()}."
    used = [int(t[len(prefix) :]) for t in taken if t.startswith(prefix) and EDITION_RE.match(t)]
    return f"{prefix}{max(used, default=0) + 1}"


# ---------------------------------------------------------------------------------------------------
# Difference and version
# ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Table:
    rows: int | None
    columns: Mapping[str, str]
    content: str  # digest of the table's files


def _tables(files: Iterable[FileEntry]) -> dict[str, _Table]:
    by_table: dict[str, list[FileEntry]] = {}
    for f in files:
        by_table.setdefault(str(f.table), []).append(f)
    out: dict[str, _Table] = {}
    for key, group in by_table.items():
        group.sort(key=lambda f: (f.repo, f.path))
        rows = None if any(f.rows is None for f in group) else sum(f.rows or 0 for f in group)
        columns = {c.name: c.type for c in group[0].columns}
        content = digest([[f.repo, f.path, f.sha256, f.schema_version] for f in group])
        out[key] = _Table(rows, columns, content)
    return out


def diff_editions(previous: EditionManifest | None, current: EditionManifest) -> EditionDiff:
    """What `current` changed against `previous`, from their manifests alone. Deterministic and ordered."""
    before = _tables(previous.files) if previous else {}
    after = _tables(current.files)
    changes: list[TableChange] = []
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        urn = Urn.parse(key)
        if old is None and new is not None:
            changes.append(
                TableChange(table=urn, change="added", rows_after=new.rows, columns_added=tuple(sorted(new.columns)))
            )
        elif new is None and old is not None:
            changes.append(TableChange(table=urn, change="removed", rows_before=old.rows))
        elif old is not None and new is not None and old.content != new.content:
            retyped = sorted(c for c in old.columns.keys() & new.columns.keys() if old.columns[c] != new.columns[c])
            changes.append(
                TableChange(
                    table=urn,
                    change="changed",
                    rows_before=old.rows,
                    rows_after=new.rows,
                    columns_added=tuple(sorted(new.columns.keys() - old.columns.keys())),
                    columns_removed=tuple(sorted(old.columns.keys() - new.columns.keys())),
                    columns_retyped=tuple(retyped),
                )
            )
    old_sources = previous.sources if previous else {}
    old_withheld: set[Urn] = set(previous.withheld) if previous else set()
    new_withheld = set(current.withheld)
    return EditionDiff(
        previous=previous.edition if previous else None,
        tables=tuple(changes),
        sources_added=tuple(sorted(current.sources.keys() - old_sources.keys())),
        sources_removed=tuple(sorted(old_sources.keys() - current.sources.keys())),
        sources_changed=tuple(
            sorted(s for s in current.sources.keys() & old_sources.keys() if current.sources[s] != old_sources[s])
        ),
        catalogue_version=(previous.catalogue_version, current.catalogue_version)
        if previous and previous.catalogue_version != current.catalogue_version
        else None,
        ontology_version=(previous.ontology_version, current.ontology_version)
        if previous and previous.ontology_version != current.ontology_version
        else None,
        policy_changed=previous is not None and previous.policy_sha256 != current.policy_sha256,
        withheld_added=tuple(sorted(new_withheld - old_withheld, key=str)),
        withheld_removed=tuple(sorted(old_withheld - new_withheld, key=str)),
    )


def bump_data_version(previous: str | None, diff: EditionDiff) -> str:
    """MAJOR when a column or table is removed or changes meaning; MINOR when a source, table or column is
    added; PATCH when only data changed. Computed from the difference, never chosen. The first is 1.0.0."""
    if previous is None:
        return FIRST_DATA_VERSION
    match = _VERSION_RE.match(previous)
    if match is None:
        raise ValueError(f"not a data version: {previous!r}")
    major, minor, patch = (int(g) for g in match.groups())
    if diff.breaking:
        return f"{major + 1}.0.0"
    if diff.additive:
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def content_id(
    files: Iterable[FileEntry],
    *,
    sources: Mapping[str, str],
    catalogue_version: str,
    ontology_version: str,
    policy_sha256: str,
    withheld: Iterable[Urn] = (),
    cards_version: str = "",
) -> str:
    """The identity of what an edition says, apart from when and by which code it was built. Two builds
    with the same content id publish nothing the second time (the Job's idempotence rule)."""
    return digest(
        {
            "files": sorted([str(f.table), f.repo, f.path, f.sha256, f.schema_version] for f in files),
            "sources": dict(sorted(sources.items())),
            "catalogue": catalogue_version,
            "ontology": ontology_version,
            "policy": policy_sha256,
            "cards": cards_version,
            "withheld": sorted(str(u) for u in withheld),
        }
    )


def assemble_manifest(
    *,
    edition: str,
    created_at: datetime,
    previous: EditionManifest | None,
    files: Iterable[FileEntry],
    sources: Mapping[str, str],
    catalogue_version: str,
    ontology_version: str,
    code_version: str,
    policy_sha256: str,
    cards_version: str = "",
    libraries: Mapping[str, str] | None = None,
    run: Urn | None = None,
    withheld: Iterable[Urn] = (),
    held: bool = False,
    held_reason: str | None = None,
) -> EditionManifest:
    """The manifest of a new edition, with its difference from `previous` and its data version computed."""
    entries = tuple(sorted(files, key=lambda f: (f.repo, f.path)))
    held_tables = tuple(sorted(withheld, key=str))
    draft = EditionManifest(
        edition=edition,
        created_at=created_at,
        previous=previous.edition if previous else None,
        held=held,
        held_reason=held_reason,
        catalogue_version=catalogue_version,
        ontology_version=ontology_version,
        code_version=code_version,
        policy_sha256=policy_sha256,
        cards_version=cards_version,
        libraries=dict(sorted((libraries or {}).items())),
        run=run,
        sources=dict(sorted(sources.items())),
        withheld=held_tables,
        files=entries,
        content_id=content_id(
            entries,
            sources=sources,
            catalogue_version=catalogue_version,
            ontology_version=ontology_version,
            policy_sha256=policy_sha256,
            withheld=held_tables,
            cards_version=cards_version,
        ),
    )
    diff = diff_editions(previous, draft)
    return draft.model_copy(
        update={"changes": diff, "data_version": bump_data_version(previous.data_version if previous else None, diff)}
    )
