"""The catalogue is read once: however often a source is looked up, a YAML file is opened and parsed one time.

Every case uses a catalogue folder of its own, so nothing another case parsed is already held."""

from __future__ import annotations

import re
import shutil
import sys
from collections import Counter
from collections.abc import Generator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

from minetl.core.errors import ChangedShapeError, IdError
from minetl.runner import catalogue as module
from minetl.runner.__main__ import app
from minetl.runner.catalogue import Catalogue, unknown_keys
from minetl.sources.catalogue import load_entry
from rebuild.test_cycle import ENTRIES, FILES, GOOD, LISTING, World, catalogue

SOURCES = (GOOD, LISTING, FILES)
CATALOG = Path(__file__).resolve().parents[3] / "catalog"
_watching: list[tuple[Path, Counter[str], Counter[str]]] = []  # root, opens by anyone, opens by the catalogue


def _on_open(event: str, args: tuple[Any, ...]) -> None:
    if event != "open" or not _watching or not isinstance(args[0], str) or not args[0].endswith(".yaml"):
        return
    root, anyone, ours = _watching[-1]
    if not Path(args[0]).is_relative_to(root):
        return
    name = Path(args[0]).relative_to(root).as_posix()
    anyone[name] += 1
    frame = sys._getframe()  # pyright: ignore[reportPrivateUsage]
    while frame.f_back is not None:
        frame = frame.f_back
        if frame.f_code.co_filename == module.__file__:
            ours[name] += 1
            return


sys.addaudithook(_on_open)  # a hook cannot be removed; it does nothing while nothing is watched


@contextmanager
def opened(root: Path) -> Generator[tuple[Counter[str], Counter[str]]]:
    """The YAML files under `root` opened inside the block: by anyone, and by the runner's catalogue."""
    anyone: Counter[str] = Counter()
    ours: Counter[str] = Counter()
    _watching.append((root, anyone, ours))
    try:
        yield anyone, ours
    finally:
        _watching.pop()


def test_a_whole_status_opens_each_yaml_file_once(tmp_path: Path) -> None:
    world = World(tmp_path, *SOURCES)
    world.run()
    fresh = Path(shutil.copytree(world.catalog, tmp_path / "fresh"))
    args = ["status", "--offline", "--store", world.url, "--catalog", str(fresh)]
    with opened(fresh) as (anyone, _):
        result = CliRunner().invoke(app, args)
    assert result.exit_code in (0, 1), result.output
    assert anyone["sources/au.yaml"] == 1
    assert set(anyone.values()) == {1}, anyone


def test_a_whole_cycle_reads_each_yaml_file_once_through_the_catalogue(tmp_path: Path) -> None:
    world = World(tmp_path, *SOURCES)
    with opened(world.catalog) as (_, ours):
        world.run()
    assert ours["sources/au.yaml"] == 1
    assert any(name.startswith("mappings/") for name in ours), ours
    assert set(ours.values()) == {1}, ours


@pytest.mark.xfail(
    strict=True,
    reason="`load_source_infos`, called once, opens each source file beside the catalogue, which has it open already",
)
def test_a_whole_cycle_opens_each_source_file_once(tmp_path: Path) -> None:
    world = World(tmp_path, *SOURCES)
    with opened(world.catalog) as (anyone, _):
        world.run()
    assert anyone["sources/au.yaml"] == 1


def test_a_second_catalogue_reads_nothing_until_a_file_changes(tmp_path: Path) -> None:
    root = catalogue(tmp_path, *SOURCES)
    first = Catalogue(root).source(GOOD)
    mapping = first.mapping
    with opened(root) as (anyone, _):
        again = Catalogue(root).source(GOOD)
        assert (again.entry, again.mapping) == (first.entry, mapping)
    assert not anyone
    (root / "sources" / "au.yaml").write_text(yaml.safe_dump({GOOD: {**ENTRIES[GOOD], "licence": "CC0-1.0"}}))
    assert Catalogue(root).source(GOOD).licence == "CC0-1.0"


def test_a_broken_file_fails_only_its_own_sources(tmp_path: Path) -> None:
    root = catalogue(tmp_path, GOOD)
    text = "nz_one: {url: [\n"
    for name in ("aa", "nz"):  # one sorts before the good file, one after
        (root / "sources" / f"{name}.yaml").write_text(text)
    with pytest.raises(yaml.YAMLError) as expected:
        yaml.safe_load(text)
    loaded = Catalogue(root)
    assert loaded.source(GOOD).entry.source_id == GOOD
    with opened(root) as (anyone, _):
        for _ in range(2):
            with pytest.raises(type(expected.value)) as found:
                loaded.source("nz_one_layer")
            assert str(found.value) == str(expected.value)
    assert anyone == {"sources/nz.yaml": 1}


def _outcome(load: Any) -> Any:
    try:
        return load()
    except (ChangedShapeError, IdError) as exc:
        return type(exc), str(exc)


def test_an_entry_is_what_load_entry_returns(tmp_path: Path) -> None:
    good = ENTRIES[GOOD]
    areas = {"au_area_layer": "one", "au_nowhere_layer": "absent", "au_flawed_layer": "flawed"}
    extra: dict[str, Any] = {
        source: {**good, "options": {**good.get("options", {}), "study_area": area}} for source, area in areas.items()
    }
    extra["au_short_layer"] = {"kind": "arcgis"}
    root = catalogue(tmp_path, GOOD, extra=extra)
    study = {"one": {"buffer_km": 5, "points": {"a": [145.0, -20.0]}}, "flawed": {"buffer_km": "wide"}}
    (root / "minetl" / "study_areas.yaml").write_text(yaml.safe_dump(study))
    loaded = Catalogue(root)
    for source in (GOOD, *extra, "au_none_layer", "Not An Id"):
        found = _outcome(partial(loaded.source, source))
        expected = _outcome(partial(load_entry, root, source))
        assert (found if isinstance(found, tuple) else found.entry) == expected, source
    assert loaded.source("au_area_layer").entry.options["envelopes"]


@pytest.mark.parametrize(
    ("key", "said"), [("cadance", "`cadance` (`cadence`?)"), ("zzz", "`zzz`")], ids=["misspelt", "unknown"]
)
def test_a_key_that_is_none_is_refused_by_name(key: str, said: str, tmp_path: Path) -> None:
    root = catalogue(tmp_path, GOOD, extra={"au_x_layer": {**ENTRIES[GOOD], key: "daily"}})
    loaded = Catalogue(root)
    with pytest.raises(ChangedShapeError, match=re.escape(f"au_x_layer in au.yaml: no such key: {said}")):
        loaded.source("au_x_layer")
    assert loaded.source(GOOD).entry.source_id == GOOD, "it is that entry's own fault"


def test_every_key_of_the_catalogue_is_one() -> None:
    entries: dict[str, dict[str, Any]] = {}
    for path in (CATALOG / "sources").glob("*.yaml"):
        entries |= module.document(path) or {}
    assert len(entries) > 500 and {s: found for s, e in entries.items() if (found := unknown_keys(e))} == {}
