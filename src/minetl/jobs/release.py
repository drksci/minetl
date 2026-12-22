"""Release one edition: gate, manifest, cards, publish. The composition S1.5's Job calls once per run.

A pure function of its ports (`EditionPublisher` over `Repository`, the gate) and its request, so the whole
flow runs against the Hub fake. The Job adds the lease, the run record and the decision to hold (D117).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from minetl.cards.generate import generate, table_source
from minetl.cards.model import CARDS_VERSION, CardInputs, DatasetInfo, Status, TableInfo
from minetl.core.editions import assemble_manifest, next_edition_id
from minetl.core.errors import EditionError
from minetl.core.ids import Urn
from minetl.core.sourceinfo import SourceInfo
from minetl.core.status import Destination
from minetl.policy.gate import RedistributeGate
from minetl.publish.config import PublishConfig
from minetl.publish.edition import REGISTRY, EditionPublisher, PublishResult
from minetl.publish.staging import StagedFile, from_parquet


@dataclass(frozen=True)
class TableInput:
    """One Parquet file of a table, as the harmonise and registry steps produce it."""

    table: Urn
    path: str
    data: bytes
    schema_version: str
    # The sources whose rows the table holds. Implied by the URN for a `sources/...` table; a registry table
    # names them, and is withheld if any of them is (D99's rule, kept in reserve).
    source_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReleaseRequest:
    tables: Sequence[TableInput]
    sources: Mapping[str, SourceInfo]
    config: PublishConfig
    dataset_cards: Mapping[str, tuple[str, str]]  # dataset -> (title, about)
    catalogue_version: str
    ontology_version: str
    code_version: str
    now: datetime
    libraries: Mapping[str, str] | None = None
    run: Urn | None = None
    source_status: Mapping[str, Status] | None = None
    table_infos: Mapping[str, TableInfo] | None = None
    notes: Mapping[str, str] | None = None
    held: bool = False
    held_reason: str | None = None


@dataclass(frozen=True)
class ReleaseOutcome:
    published: PublishResult | None  # None: nothing changed, or nothing was written
    edition: str
    withheld: tuple[Urn, ...]
    unchanged: bool


def release_edition(*, publisher: EditionPublisher, gate: RedistributeGate, request: ReleaseRequest) -> ReleaseOutcome:
    state = publisher.state()
    staged: list[StagedFile] = []
    withheld: set[Urn] = set()
    used_sources: set[str] = set()
    for t in request.tables:
        implied = table_source(t.table)
        source_ids = (implied,) if implied else t.source_ids
        verdict = gate.of_sources(source_ids)
        licences = {request.sources[s].licence for s in source_ids if s in request.sources}
        home = request.config.share_alike_home(licences)
        file = from_parquet(t.table, t.path, t.data, destination=verdict, schema_version=t.schema_version, home=home)
        if verdict is Destination.PUBLIC:
            staged.append(file)
            used_sources.update(source_ids)
        else:
            withheld.add(t.table)
    public = [f for f in staged if f.destination is Destination.PUBLIC]
    if not public:
        raise EditionError("the gate left nothing to publish")
    unknown = sorted(used_sources - request.sources.keys())
    if unknown:
        raise EditionError(f"tables name sources the catalogue does not have: {unknown}")

    edition = next_edition_id(request.now.date(), state.taken)
    manifest = assemble_manifest(
        edition=edition,
        created_at=request.now,
        previous=state.current,
        files=[f.entry(request.config.repo_id(f.dataset)) for f in public],
        sources={sid: request.sources[sid].entry_sha256 for sid in sorted(used_sources)},
        catalogue_version=request.catalogue_version,
        ontology_version=request.ontology_version,
        code_version=request.code_version,
        policy_sha256=gate.policy_sha256,
        cards_version=CARDS_VERSION,
        libraries=request.libraries,
        run=request.run,
        withheld=withheld,
        held=request.held,
        held_reason=request.held_reason,
    )
    if publisher.is_unchanged(manifest, state):
        return ReleaseOutcome(None, edition, tuple(sorted(withheld, key=str)), True)

    datasets = sorted({REGISTRY, *(f.dataset for f in public)})
    inputs = CardInputs(
        manifest=manifest,
        history=state.history,
        datasets=tuple(
            DatasetInfo(
                name=d,
                repo=request.config.repo_id(d),
                title=request.dataset_cards[d][0],
                about=request.dataset_cards[d][1],
                kind=request.config.kinds[d],
                hub_licence=next((s.hub_licence for s in request.config.share_alike.values() if s.dataset == d), None),
            )
            for d in datasets
        ),
        sources=tuple(request.sources[s] for s in sorted(request.sources)),
        source_status=dict(request.source_status or {}),
        tables=dict(request.table_infos or {}),
        notes=dict(request.notes or {}),
    )
    result = publisher.publish(manifest, public, generate(inputs), state)
    return ReleaseOutcome(result, edition, tuple(sorted(withheld, key=str)), result is None)
