"""The guide says what the code and the catalogue say, and its links lead somewhere."""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import fields
from pathlib import Path

import pytest

from minetl.connectors import registry
from minetl.connectors.ports import Backoff, Limits
from minetl.contracts.states import NotFilled, SourceState
from minetl.contracts.types import ErrorClass, Storage, UnitStatus
from minetl.runner import guide
from minetl.runner.catalogue import unknown_keys
from minetl.sources.catalogue import SourceEntry

ROOT = Path(__file__).resolve().parents[3]
PAGES = [ROOT / "README.md", *sorted((ROOT / guide.GUIDE).rglob("*.md"))]


@pytest.mark.parametrize("file", guide.PARTS)
def test_a_generated_part_is_what_the_code_and_the_catalogue_say(file: str) -> None:
    page = (ROOT / guide.GUIDE / file).read_text()
    is_same = page == guide.made(page, guide.PARTS[file], ROOT / "catalog")
    assert is_same, f"{file} is behind: run `python -m minetl.runner.guide`"


def test_every_connector_and_every_reason_is_in_the_guide() -> None:
    connectors = (ROOT / guide.GUIDE / "connectors.md").read_text()
    assert not [k for k in registry.kinds() if f"### `{k}`\n" not in connectors]
    assert guide.REASONS.keys() == {str(r) for r in NotFilled}


def test_every_state_is_explained() -> None:
    page = (ROOT / guide.GUIDE / "runs.md").read_text()
    assert not [s for s in SourceState if f"| `{s}` |" not in page]


def test_every_error_class_storage_mode_and_unit_status_is_explained() -> None:
    runs, write, pull = ((ROOT / guide.GUIDE / f).read_text() for f in ("runs.md", "write.md", "pull.md"))
    assert not [e for e in ErrorClass if f"| `{e}` |" not in runs]
    assert not [u for u in UnitStatus if f"| `{u}` |" not in write]
    assert not [s for s in Storage if f"| `{s}` |" not in pull]


def test_every_setting_of_an_entry_is_in_the_guide() -> None:
    keys = {key for group in guide.SETTINGS.values() for key in group}
    ours = {"source_id", "entry_sha256"}  # the entry's own name, and what is worked out from it
    assert SourceEntry.model_fields.keys() - keys - ours == {"backoff", "limits"}
    assert not unknown_keys(dict.fromkeys(keys))
    parts = {"backoff": Backoff, "limits": Limits}
    assert guide.TRYING.keys() == {f"{name}.{f.name}" for name, part in parts.items() for f in fields(part)}


def _anchors(page: Path) -> set[str]:
    heads = re.findall(r"^#+ (.+)$", page.read_text(), re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in heads}


@pytest.mark.parametrize("page", PAGES, ids=[str(p.relative_to(ROOT)) for p in PAGES])
def test_a_link_within_the_repository_leads_somewhere(page: Path) -> None:
    text = re.sub(r"```.*?```", "", page.read_text(), flags=re.S)
    for target in re.findall(r"\]\((?!https?:)([^)\s]+)\)", text):
        path, _, anchor = target.partition("#")
        to = (page.parent / path).resolve() if path else page
        assert to.exists(), f"{page.name}: {target}"
        assert not anchor or anchor in _anchors(to), f"{page.name}: {target}"


def test_the_name_of_a_page_or_heading_is_one_word() -> None:
    """Names from the code, in backticks, are kept as they are."""
    pages = sorted((ROOT / guide.GUIDE).rglob("*.md"))
    prose = {str(p): re.sub(r"```.*?```", "", p.read_text(), flags=re.S) for p in pages}
    heads = [(name, h) for name, text in prose.items() for h in re.findall(r"^#+ (.+)$", text, re.M)]
    assert not [(name, h) for name, h in heads if not re.fullmatch(r"\w+|`[^`]+`", h)]
    assert not [p.name for p in pages if "-" in p.stem]


EXAMPLES = sorted(path.stem for path in (ROOT / "examples").glob("*.py"))


@pytest.mark.parametrize("name", EXAMPLES)
def test_an_example_has_its_page_its_output_and_a_place_in_the_gallery(name: str) -> None:
    code = (ROOT / "examples" / f"{name}.py").read_text(encoding="utf-8")
    compile(code, name, "exec")
    assert max(map(len, code.splitlines())) <= 92, "a reader has to scroll sideways"
    assert (ROOT / "examples" / f"{name}.txt").read_text(encoding="utf-8").strip()
    page = (ROOT / guide.GUIDE / "examples" / f"{name}.md").read_text(encoding="utf-8")
    assert f"<!-- example: {name} -->" in page
    assert f"['{name}', " in (ROOT / "site/scripts/figures.mjs").read_text(encoding="utf-8")


def test_the_example_of_a_sync_prints_what_its_page_shows() -> None:
    """It needs no network: the publisher is a server on this computer."""
    script = ROOT / "examples" / "sync.py"
    done = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=120, check=False)
    assert done.stdout == script.with_suffix(".txt").read_text(encoding="utf-8"), done.stderr
