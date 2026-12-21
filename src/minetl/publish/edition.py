"""Publishing one edition to the Hub repositories, and reading what is published (ARCHITECTURE sections 2, 3, 12).

How a publish works:

1. Read every repository's head once. List its files at that head and keep only the staged files whose
   bytes differ, plus deletions of managed files the edition no longer has.
2. One `create_commit` per changed repository, each naming its head as `parent_commit`. If a branch moved
   in between, the Hub refuses and nothing is written there (`StoreConflictError`); the edition manifest has
   not been written either, so the last good edition is still current, and a rerun completes the rest.
3. The edition manifest `editions/<id>.json` and the small pointer `editions/current.json` (an `EditionPointer`) go
   last, in one commit of the registry. Then each repository is tagged with the edition id. A held edition does all
   of this on the branch `held-<id>`, moves no pointer and makes no tag.

Nothing is committed when the content id equals the current edition's: a rerun with no change publishes nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from minetl.core.canon import canonical_json, sha256_hex
from minetl.core.editions import EditionManifest, EditionPointer, pointer_of
from minetl.core.errors import EditionError, GateRefusedError
from minetl.core.ids import EDITION_RE
from minetl.core.paths import CURRENT
from minetl.core.remote import same_content
from minetl.core.status import Destination
from minetl.publish.layout import edition_path, is_managed
from minetl.publish.ports import Repository
from minetl.publish.staging import StagedFile

REGISTRY = "registry"
HELD_PREFIX = "held-"
MAIN = "main"


@dataclass(frozen=True)
class PublishedState:
    """What the registry says is published, read once before an edition is built."""

    current: EditionManifest | None
    history: tuple[EditionManifest, ...]  # every edition on main, newest first, current included
    taken: frozenset[str]  # edition ids in use: published, held, or tagged


@dataclass(frozen=True)
class PublishResult:
    manifest: EditionManifest  # with `commits` filled
    held: bool
    revision: str  # the branch written: main, or held-<id>
    commits: Mapping[str, str]  # repo id -> commit that carries the edition's data
    manifest_commit: str
    changed: tuple[str, ...] = field(default=())  # repo ids that got a data commit


class EditionPublisher:
    def __init__(self, repos: Mapping[str, Repository]) -> None:
        """`repos` maps a dataset name to its repository; the registry is required."""
        if REGISTRY not in repos:
            raise EditionError("the registry repository is required")
        self._repos = dict(repos)

    # -- reading ------------------------------------------------------------------------------------

    def state(self) -> PublishedState:
        registry = self._repos[REGISTRY]
        head = registry.head(MAIN)
        history: list[EditionManifest] = []
        taken: set[str] = set()
        current: EditionManifest | None = None
        if head is not None:
            tree = registry.tree(head)
            for path in sorted(tree, reverse=True):
                name = path.removeprefix("editions/").removesuffix(".json")
                if path.startswith("editions/") and path.endswith(".json") and EDITION_RE.match(name):
                    raw = registry.read(path, head)
                    if raw is not None:
                        history.append(EditionManifest.model_validate_json(raw))
            history.sort(key=lambda m: (m.created_at, m.edition), reverse=True)
            raw_current = registry.read(CURRENT, head)
            if raw_current:
                pointer = EditionPointer.model_validate_json(raw_current)
                current = next((m for m in history if m.edition == pointer.edition), None)
                if current is None:
                    raise EditionError(f"{CURRENT} names {pointer.edition}, which has no manifest")
            taken |= {m.edition for m in history}
        refs = registry.refs()
        for name in [*refs.branches, *refs.tags]:
            candidate = name.removeprefix(HELD_PREFIX)
            if EDITION_RE.match(candidate):
                taken.add(candidate)
        return PublishedState(current, tuple(history), frozenset(taken))

    def is_unchanged(self, manifest: EditionManifest, state: PublishedState) -> bool:
        return state.current is not None and state.current.content_id == manifest.content_id and not manifest.held

    # -- writing ------------------------------------------------------------------------------------

    def publish(
        self,
        manifest: EditionManifest,
        files: Sequence[StagedFile],
        generated: Mapping[str, Mapping[str, bytes]],
        state: PublishedState,
    ) -> PublishResult | None:
        """Write one edition. Returns None, having written nothing, when it equals the current one."""
        if self.is_unchanged(manifest, state):
            return None
        self._check(manifest, files, generated)
        held = manifest.held
        revision = f"{HELD_PREFIX}{manifest.edition}" if held else MAIN

        by_dataset: dict[str, dict[str, bytes]] = {}
        for f in files:
            by_dataset.setdefault(f.dataset, {})[f.path] = f.data
        datasets = sorted(by_dataset.keys() | {REGISTRY})
        wanted: dict[str, dict[str, bytes]] = {}
        for dataset in datasets:
            wanted[dataset] = {**by_dataset.get(dataset, {}), **dict(generated.get(dataset, {}))}
        # The registry carries the status manifest and the cards; nothing else may overwrite a data path.
        for dataset in datasets:
            clash = sorted(set(by_dataset.get(dataset, {})) & set(generated.get(dataset, {})))
            if clash:
                raise EditionError(f"generated files would overwrite data files in {dataset}: {clash[:3]}")

        # 1. read every head first, so a missing repository fails before anything is written
        heads: dict[str, str] = {}
        for dataset in datasets:
            head = self._repos[dataset].head(MAIN)
            if head is None:
                raise EditionError(f"{self._repos[dataset].repo_id} has no {MAIN} branch; create the repository first")
            heads[dataset] = head

        # 2. one commit per repository, only with what changed; the registry's manifest comes last
        commits: dict[str, str] = {}
        changed: list[str] = []
        for dataset in sorted(datasets, key=lambda d: d == REGISTRY):
            repo, head = self._repos[dataset], heads[dataset]
            remote = repo.tree(head)
            add = {p: b for p, b in sorted(wanted[dataset].items()) if not same_content(remote.get(p), b)}
            delete = [p for p in sorted(remote) if is_managed(p) and p not in wanted[dataset]]
            parent = head
            if held and (add or delete or dataset == REGISTRY):
                repo.create_branch(revision, head)
            if add or delete:
                parent = repo.commit(
                    add=add,
                    delete=delete,
                    message=f"Edition {manifest.edition}" + (" (held)" if held else ""),
                    parent=head,
                    revision=revision,
                )
                changed.append(repo.repo_id)
            commits[repo.repo_id] = parent

        final = manifest.model_copy(update={"commits": dict(sorted(commits.items()))})
        body = canonical_json(final)
        registry = self._repos[REGISTRY]
        pointer = {edition_path(manifest.edition): body}
        if not held:
            pointer[CURRENT] = canonical_json(pointer_of(final, sha256_hex(body)))
        manifest_commit = registry.commit(
            add=pointer,
            delete=(),
            message=f"Edition {manifest.edition}: manifest",
            parent=commits[registry.repo_id],
            revision=revision,
        )
        if not held:
            for dataset in datasets:
                repo = self._repos[dataset]
                repo.tag(manifest.edition, manifest_commit if dataset == REGISTRY else commits[repo.repo_id])
        return PublishResult(final, held, revision, dict(sorted(commits.items())), manifest_commit, tuple(changed))

    def _check(
        self, manifest: EditionManifest, files: Sequence[StagedFile], generated: Mapping[str, Mapping[str, bytes]]
    ) -> None:
        """The publisher's own refusals, whatever the caller did before: gate verdicts and paths."""
        refused = sorted(str(f.table) for f in files if f.destination is not Destination.PUBLIC)
        if refused:
            raise GateRefusedError(f"the gate did not mark these public; refusing to publish {sorted(set(refused))}")
        for f in files:
            f.check_path()
        listed = {(f.table, f.path, f.sha256) for f in manifest.files}
        staged = {(f.table, f.path, f.sha256) for f in files}
        if listed != staged:
            raise EditionError("the manifest does not list exactly the staged files")
        for dataset in generated:
            if dataset not in self._repos:
                raise EditionError(f"generated files for unknown dataset {dataset!r}")
