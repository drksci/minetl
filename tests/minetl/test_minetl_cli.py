from pathlib import Path

import yaml
from typer.testing import CliRunner

from minetl import __version__
from minetl.cli import app
from minetl.core.ids import Urn

runner = CliRunner()


def test_version_and_status() -> None:
    version = runner.invoke(app, ["--version"])
    assert version.exit_code == 0 and __version__ in version.output
    status = runner.invoke(app, ["status"])
    assert status.exit_code == 0 and "no editions" in status.output


def test_publish_yaml_ids_are_valid_dataset_urns() -> None:
    path = Path(__file__).resolve().parents[2] / "catalog" / "minetl" / "publish.yaml"
    datasets = yaml.safe_load(path.read_text())["datasets"]
    for noun, hub_id in datasets.items():
        assert Urn.parse(f"urn:minetl:dataset:{noun}")
        assert hub_id.startswith("drksci/minetl")
