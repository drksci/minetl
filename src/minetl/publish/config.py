"""`catalog/minetl/publish.yaml`: where editions go."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, cast

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from minetl.core.errors import EditionError


class PublishConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int
    datasets: dict[str, str]  # dataset name -> Hub repo id
    ops_bucket: str
    job: str
    kinds: dict[str, Literal["raw", "materialised"]]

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
