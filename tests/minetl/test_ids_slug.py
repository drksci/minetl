"""Page slugs (IDENTIFIERS.md section 3) against the fixture the site's TypeScript tests read too."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from minetl.core.ids import Urn, slug

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "slugs.json").read_text())
COUNTRIES = {code: c["name"] for code, c in yaml.safe_load((ROOT / "catalog" / "countries.yaml").read_text()).items()}


def test_slugs_match_the_shared_fixture() -> None:
    for urn, expected in FIXTURE["pairs"]:
        assert slug(Urn.parse(urn), COUNTRIES) == expected, urn


def test_every_catalogued_country_has_a_name() -> None:
    codes = {p.stem.upper() for p in (ROOT / "catalog" / "sources").glob("*.yaml")}
    assert codes <= COUNTRIES.keys(), sorted(codes - COUNTRIES.keys())
