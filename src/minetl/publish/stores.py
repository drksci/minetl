"""Store adapters: a local directory and the Hub. Both address bytes by URN through `layout.store_location`."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path

from minetl.core.canon import sha256_hex
from minetl.core.errors import MinetlError, StoreConflictError
from minetl.core.ids import Urn
from minetl.publish.layout import store_location, table_urn_of_folder
from minetl.publish.ports import Repository


def _urn_of(dataset: str, path: str) -> Urn | None:
    folder, _, name = path.rpartition("/")
    if path.startswith("editions/") and path.endswith(".json") and name != "current.json":
        return Urn.parse(f"urn:minetl:edition:{name.removesuffix('.json')}")
    return table_urn_of_folder(dataset, folder)


def _under(prefix: Urn, urn: Urn) -> bool:
    return urn.kind is prefix.kind and (urn.id == prefix.id or urn.id.startswith(f"{prefix.id}/"))


class LocalStore:
    """Files under `root/<dataset>/<path>`. Used for dry runs and tests; never talks to a network."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _file(self, urn: Urn) -> Path:
        dataset, path = store_location(urn)
        return self._root / dataset / path

    def read(self, urn: Urn) -> bytes:
        return self._file(urn).read_bytes()

    def hash(self, urn: Urn) -> str | None:
        file = self._file(urn)
        return sha256_hex(file.read_bytes()) if file.is_file() else None

    def write(self, urn: Urn, data: bytes) -> str:
        digest = sha256_hex(data)
        existing = self.hash(urn)
        if existing is not None and existing != digest:
            raise StoreConflictError(f"{urn} already holds different content")
        if existing is None:
            file = self._file(urn)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        return digest

    def list(self, prefix: Urn) -> Iterator[Urn]:
        seen: set[Urn] = set()
        for file in sorted(p for p in self._root.rglob("*") if p.is_file()):
            rel = file.relative_to(self._root).as_posix()
            dataset, _, path = rel.partition("/")
            urn = _urn_of(dataset, path)
            if urn is not None and urn not in seen and _under(prefix, urn):
                seen.add(urn)
                yield urn


class HubStore:
    """The same addresses on the Hub, at a branch head. A write is one conditional commit; an address that
    holds different bytes is a conflict, as everywhere. Editions are published by `EditionPublisher`, not here."""

    def __init__(self, repos: Mapping[str, Repository], revision: str = "main") -> None:
        self._repos = dict(repos)
        self._revision = revision

    def _locate(self, urn: Urn) -> tuple[Repository, str]:
        dataset, path = store_location(urn)
        try:
            return self._repos[dataset], path
        except KeyError:
            raise MinetlError(f"no repository for dataset {dataset!r}") from None

    def read(self, urn: Urn) -> bytes:
        repo, path = self._locate(urn)
        data = repo.read(path, self._revision)
        if data is None:
            raise FileNotFoundError(f"{urn} is not in {repo.repo_id}@{self._revision}")
        return data

    def hash(self, urn: Urn) -> str | None:
        repo, path = self._locate(urn)
        data = repo.read(path, self._revision)
        return None if data is None else sha256_hex(data)

    def write(self, urn: Urn, data: bytes) -> str:
        repo, path = self._locate(urn)
        digest = sha256_hex(data)
        head = repo.head(self._revision)
        if head is None:
            raise MinetlError(f"{repo.repo_id} has no branch {self._revision}")
        existing = repo.read(path, head)
        if existing is not None:
            if sha256_hex(existing) != digest:
                raise StoreConflictError(f"{urn} already holds different content in {repo.repo_id}")
            return digest
        repo.commit(add={path: data}, delete=(), message=f"Add {urn}", parent=head, revision=self._revision)
        return digest

    def list(self, prefix: Urn) -> Iterator[Urn]:
        seen: set[Urn] = set()
        for dataset, repo in sorted(self._repos.items()):
            head = repo.head(self._revision)
            if head is None:
                continue
            for path in sorted(repo.tree(head)):
                urn = _urn_of(dataset, path)
                if urn is not None and urn not in seen and _under(prefix, urn):
                    seen.add(urn)
                    yield urn


class LocalObjectStore:
    """An `ObjectStore` that is a directory. A path may not leave it."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _file(self, path: str) -> Path:
        target = (self._root / path).resolve()
        if not target.is_relative_to(self._root.resolve()):
            raise MinetlError(f"path {path!r} leaves the store")
        return target

    def get(self, path: str) -> bytes | None:
        file = self._file(path)
        return file.read_bytes() if file.is_file() else None

    def exists(self, path: str) -> bool:
        return self._file(path).is_file()

    def put(self, path: str, data: bytes, *, overwrite: bool = False) -> None:
        file = self._file(path)
        if file.is_file() and not overwrite:
            if file.read_bytes() == data:
                return
            raise StoreConflictError(f"{path} already holds different bytes")
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_name(file.name + ".part")
        tmp.write_bytes(data)
        tmp.replace(file)

    def list(self, prefix: str = "") -> Iterator[str]:
        base = self._root.resolve()
        for file in sorted(p for p in base.rglob("*") if p.is_file() and not p.name.endswith(".part")):
            path = file.relative_to(base).as_posix()
            if path.startswith(prefix):
                yield path
