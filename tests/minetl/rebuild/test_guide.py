"""The guide says what the code and the catalogue say, and its links lead somewhere."""

from __future__ import annotations

import json
import os
import re
import shutil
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
def test_an_example_has_its_page_and_its_output(name: str) -> None:
    code = (ROOT / "examples" / f"{name}.py").read_text(encoding="utf-8")
    compile(code, name, "exec")
    assert max(map(len, code.splitlines())) <= 92, "a reader has to scroll sideways"
    assert (ROOT / "examples" / f"{name}.txt").read_text(encoding="utf-8").strip()
    page = (ROOT / guide.GUIDE / "examples" / f"{name}.md").read_text(encoding="utf-8")
    assert f"<!-- example: {name} -->" in page


def _asked(story: str, county: Path) -> tuple[str, str]:
    """What the Python of a story prints, and what its page says that it prints."""
    page = (ROOT / guide.GUIDE / "examples" / f"{story}.md").read_text(encoding="utf-8")
    code = re.search(r"```python[^\n]*\n(.*?)```", page, re.S)
    shown = re.search(r'```text title="Output"[^\n]*\n(.*?)```', page, re.S)
    assert code and shown
    program = code[1].replace("examples/acme", str(county))
    done = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=60, check=False)
    return done.stdout or done.stderr, shown[1]


def test_an_office_is_added_as_the_guide_says(tmp_path: Path) -> None:
    """The page of the newcomer, followed to the letter: its file, its line, its two outputs. It needs no network."""
    county = tmp_path / "acme"
    shutil.copytree(ROOT / "examples/acme", county, ignore=shutil.ignore_patterns("out"))
    page = (ROOT / guide.GUIDE / "examples/newcomer.md").read_text(encoding="utf-8")
    text, offices, query, table, answer = (
        re.findall(rf"```{re.escape(kind)}[^\n]*\n(.*?)```", page, re.S)[at]
        for kind, at in (
            ('text title="examples/acme/police_station.csv"', 0),
            ('python title="examples/acme.py" ins={5}', 0),
            ('python title="sightings.py"', 0),
            ('text title="Output"', 0),
            ('text title="Output"', 1),
        )
    )
    program = ROOT / "examples/acme.py"

    def run(code: str) -> str:
        command = [sys.executable, "-c", f"__file__ = {str(program)!r}\n{code}", str(county)]
        done = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
        assert not done.returncode, done.stdout + done.stderr
        return done.stdout

    before = program.read_text(encoding="utf-8")
    run(before)
    (county / "police_station.csv").write_text(text, encoding="utf-8")
    after = re.sub(r"^OFFICES = \{.*?^\}\n", lambda _: offices, before, flags=re.M | re.S)
    assert after != before
    printed = run(after).splitlines()
    new = printed.index("police_station: downloaded, 1 kept")
    assert [line for line in printed[:new] if "kept" in line] + printed[new:] == table.splitlines()
    assert run(query.replace("examples/acme", str(county))) == answer


def test_the_haunted_houses_print_what_the_guide_shows(tmp_path: Path) -> None:
    """The front page, step by step: a first run, the same again, a change, and a broken list. No network."""
    county = tmp_path / "acme"
    shutil.copytree(ROOT / "examples/acme", county, ignore=shutil.ignore_patterns("out"))
    front = (ROOT / "site/src/content/docs/index.mdx").read_text(encoding="utf-8")

    def run() -> str:
        command = [sys.executable, ROOT / "examples/acme.py", county]
        done = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
        assert not done.returncode, done.stderr
        return done.stdout

    first = run()
    assert first == (ROOT / "examples/acme.txt").read_text(encoding="utf-8")
    assert first in front
    again = [line for line in run().splitlines() if "kept" in line]
    assert "\n".join(again) in front
    joined = subprocess.run(
        [sys.executable, ROOT / "examples/twins.py", county], capture_output=True, text=True, timeout=120, check=True
    )
    assert joined.stdout == (ROOT / "examples/twins.txt").read_text(encoding="utf-8")
    assert joined.stdout in front
    printed, shown = _asked("gap", county)
    assert printed == shown
    houses = county / "town_hall.csv"
    houses.write_text(houses.read_text(encoding="utf-8").replace("COTTAGE,13,", "COTTAGE,1300,"), encoding="utf-8")
    changed = run().splitlines()
    assert "\n".join([*changed[:5], *again[1:]]) in front
    printed, shown = _asked("typo", county)
    assert printed == shown
    told = subprocess.run(
        [sys.executable, ROOT / "examples/versions.py", county], capture_output=True, text=True, timeout=60, check=True
    )
    assert told.stdout == (ROOT / "examples/versions.txt").read_text(encoding="utf-8")

    houses.write_text("<html>Back soon!</html>", encoding="utf-8")
    broken = subprocess.run(
        [sys.executable, ROOT / "examples/acme.py", county], capture_output=True, text=True, timeout=120, check=False
    )
    assert broken.returncode
    said = re.search(r"held: .*? stays until the drop is accepted", broken.stdout + broken.stderr)
    assert said and said[0] in front
    assert len(list(county.glob("out/store/snapshots/xx_town_hall/*.json"))) == 2


def test_the_map_of_the_flood_shows_what_its_program_says(tmp_path: Path) -> None:
    """The program prints what the page says, and the map has the numbers that the program works out."""
    county = tmp_path / "acme"
    shutil.copytree(ROOT / "examples/acme", county, ignore=shutil.ignore_patterns("out"))
    ran = subprocess.run(
        [sys.executable, ROOT / "examples/flood.py", county], capture_output=True, text=True, timeout=120, check=True
    )
    assert ran.stdout == (ROOT / "examples/flood.txt").read_text(encoding="utf-8")
    path = os.pathsep.join([str(ROOT / "src"), str(ROOT / "examples"), str(ROOT / "site/scripts")])
    code = "import json, flood, flood_map; g = flood.Ground(); print(json.dumps(flood_map.numbers(g, flood.Creek(g))))"
    again = subprocess.run(
        [sys.executable, "-c", code, county], capture_output=True, text=True, timeout=120, check=True,
        env={**os.environ, "PYTHONPATH": path},
    )  # fmt: skip
    drawn = json.loads((ROOT / "site/scripts/flood.json").read_text(encoding="utf-8"))
    assert json.loads(again.stdout) == drawn["numbers"]
