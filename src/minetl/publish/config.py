"""`catalog/minetl/publish.yaml`: where editions go."""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path
from typing import Literal, cast

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from minetl.core.errors import EditionError


class CardText(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str
    about: str


class ResultsConfig(BaseModel):
    """Request outputs the Job reads before its facets (docs/minetl/DELIVERY.md "Request outputs -> next edition")."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    store: Literal["blobs"]  # the store they are kept in: the blob store, never the private ops bucket
    tables: tuple[str, ...]  # derived table ids (`derived/<group>/<facet>`), request-only
    publish: tuple[str, ...] = ()  # those of `tables` that are themselves edition tables, as materialised

    @model_validator(mode="after")
    def _published_are_read(self) -> ResultsConfig:
        if unread := sorted(set(self.publish) - set(self.tables)):
            raise ValueError(f"results.publish names tables that results.tables does not: {', '.join(unread)}")
        return self


class ShareAlike(BaseModel):
    """Where the tables of a share-alike licence go, and the Hub's id of that licence for the dataset card."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    dataset: str
    hub_licence: str


class PublishConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int
    datasets: dict[str, str]  # dataset name -> Hub repo id
    ops_bucket: str
    blobs: str | None = None  # the content-addressed public store (figures, plan sheets): never an edition dataset
    results: ResultsConfig | None = None
    job: str
    kinds: dict[str, Literal["raw", "materialised"]]
    # The sources the Job runs: catalogue entry ids. The Job reads their `kind` and picks the connector; adding a
    # source is a catalogue entry and a line here, never a change to the Job.
    sources: tuple[str, ...]
    cards: dict[str, CardText]  # dataset -> card title and about
    share_alike: dict[str, ShareAlike] = {}  # licence id -> where every table resting on such a source is published
    # An edition is held, not published, when a table loses more than this share of its rows (D97, D117).
    hold_row_drop: float = 0.10
    # Run every procedural facet the catalogue declares after harmonising, and publish their outputs (`derived`).
    facets: bool = False

    def share_alike_home(self, licences: Collection[str | None]) -> str | None:
        """The dataset a table resting on these licences must be published in; None when no licence asks for one."""
        homes = sorted({s.dataset for licence, s in self.share_alike.items() if licence in licences})
        if len(homes) > 1:
            raise EditionError(f"one table rests on share-alike licences of different datasets: {homes}")
        return homes[0] if homes else None

    def repo_id(self, dataset: str) -> str:
        try:
            return self.datasets[dataset]
        except KeyError:
            raise EditionError(f"no repository is configured for dataset {dataset!r}") from None

    def dataset_of(self, repo_id: str) -> str:
        for name, rid in self.datasets.items():
            if rid == repo_id:
                return name
        raise EditionError(f"{repo_id} is not one of the configured repositories")


def load_config(path: Path) -> PublishConfig:
    try:
        return PublishConfig.model_validate(cast("object", yaml.safe_load(path.read_text())))
    except ValidationError as exc:
        raise EditionError(f"{path}: {exc.errors()[0]['loc']}: {exc.errors()[0]['msg']}") from None
