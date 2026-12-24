"""Landing over the fake CKAN portal: the adapter contract for the `ckan` connector."""

from __future__ import annotations

import asyncio
from pathlib import Path

from minetl.harness.adapter_contract import assert_adapter_contract
from rebuild.serving import CASES, Down, adapter


def test_the_ckan_connector_passes_the_adapter_contract(tmp_path: Path) -> None:
    case = CASES["ckan"]
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(case.spec, case.serve()),
            lambda: adapter(case.spec, Down()),
            tmp_path,
            expect_columns=(case.column,),
        )
    )
