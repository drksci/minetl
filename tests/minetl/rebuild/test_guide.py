"""The guide says what the code and the catalogue say, and its links lead somewhere."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from minetl.connectors import registry
from minetl.contracts.states import NotFilled, SourceState
from minetl.runner import guide

ROOT = Path(__file__).resolve().parents[3]
PAGES = [ROOT / "README.md", *sorted((ROOT / guide.GUIDE).glob("*.md"))]


@pytest.mark.parametrize("file", guide.PARTS)
def test_a_generated_part_is_what_the_code_and_the_catalogue_say(file: str) -> None:
    name, make = guide.PARTS[file]
    page = (ROOT / guide.GUIDE / file).read_text()
    is_same = page == guide.written(page, name, make(ROOT / "catalog"))
    assert is_same, f"{file} is behind: run `python -m minetl.runner.guide`"


def test_every_connector_and_every_source_is_in_the_guide() -> None:
    connectors = (ROOT / guide.GUIDE / "connectors.md").read_text()
    assert not [k for k in registry.kinds() if f"### `{k}`\n" not in connectors]
    sources = (ROOT / guide.GUIDE / "sources.md").read_text()
    infos = guide.load_source_infos(ROOT / "catalog")
    assert not [s for s in infos if f"`{s}`" not in sources]
    assert guide.REASONS.keys() == {str(r) for r in NotFilled}


def test_every_state_is_explained() -> None:
    page = (ROOT / guide.GUIDE / "running.md").read_text()
    assert not [s for s in SourceState if f"| `{s}` |" not in page]


def _anchors(page: Path) -> set[str]:
    heads = re.findall(r"^#+ (.+)$", page.read_text(), re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in heads}


@pytest.mark.parametrize("page", PAGES, ids=[p.name for p in PAGES])
def test_a_link_within_the_repository_leads_somewhere(page: Path) -> None:
    text = re.sub(r"```.*?```", "", page.read_text(), flags=re.S)
    for target in re.findall(r"\]\((?!https?:)([^)\s]+)\)", text):
        path, _, anchor = target.partition("#")
        to = (page.parent / path).resolve() if path else page
        assert to.exists(), f"{page.name}: {target}"
        assert not anchor or anchor in _anchors(to), f"{page.name}: {target}"
