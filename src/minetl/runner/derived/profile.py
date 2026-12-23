"""`site_profile` in `run`: the current rule over the published sites, their members and every statement.

One step, partition `all`, built from published files only and read by column: of each statement partition only the
rows of the attributes the facet file names are kept. It builds nothing while an input is not published, the table of
the database that states resources included: without it every site's `has_resource` would read as unknown.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

import pyarrow as pa
import pyarrow.compute as pc

from minetl.contracts import input_hash
from minetl.engine.app import Step
from minetl.producers.profile import (
    RESOURCES,
    RESOURCES_SOURCE,
    SITE_PROFILE,
    rule_files,
    rule_reads,
    site_profile_rows,
)
from minetl.runner.derived.reader import Reader

ALL = "all"
SITE_COLUMNS = ("id", "name", "licence")
MEMBER_COLUMNS = ("site_id", "namespace", "key")


@dataclass
class _Read:
    sites: pa.Table
    members: pa.Table
    statements: list[pa.Table]
    resources: pa.Table


async def _paths(reader: Reader, facet: str) -> list[str]:
    return [p for found in (await reader.facet(facet)).values() for p in found]


async def profile_steps(reader: Reader) -> Sequence[Step]:
    statements = await reader.facet("statement")
    sites, members = await _paths(reader, "site"), await _paths(reader, "site_member")
    resources = await reader.tables(RESOURCES_SOURCE, RESOURCES)
    if not (statements and sites and members and resources):
        return []
    catalogue = reader.catalogue
    licences = {s: catalogue.source(s).licence for s in (*statements, RESOURCES_SOURCE)}
    attributes, columns, key_column = rule_reads(catalogue.root)
    paths = [p for found in statements.values() for p in found]
    inputs = {p: await reader.content(p) for p in (*paths, *sites, *members, *resources)}
    rule = [hashlib.sha256(f.read_bytes()).hexdigest() for f in rule_files(catalogue.root)]

    async def load() -> _Read:
        wanted = pa.array(attributes, pa.string())
        kept: list[pa.Table] = []
        for path in paths:  # a partition at a time, so only the rows the rule reads are held together
            part = await reader.table(path, columns)
            kept.append(part.filter(pc.is_in(part["attribute"], value_set=wanted)))
        site = pa.concat_tables([await reader.table(p, SITE_COLUMNS) for p in sites])
        return _Read(
            sites=site.rename_columns(["site_id", *SITE_COLUMNS[1:]]),
            members=pa.concat_tables([await reader.table(p, MEMBER_COLUMNS) for p in members]),
            statements=kept,
            resources=pa.concat_tables([await reader.table(p, [key_column]) for p in resources]),
        )

    def compute(read: _Read) -> dict[str, pa.Table]:
        return site_profile_rows(
            read.sites, read.members, read.statements, read.resources, catalog=catalogue.root, licences=licences
        )

    hashed = input_hash(inputs, {"licences": licences, "rule": rule})
    return [Step(producer=SITE_PROFILE, partition=ALL, input_hash=hashed, load=load, compute=compute)]
