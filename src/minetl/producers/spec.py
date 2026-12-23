"""What a producer declares: its id and version (part of every row it writes) and the tables it writes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from minetl.contracts import Origin
from minetl.contracts.names import check_name, check_version
from minetl.contracts.states import Cost, OutputKind


@dataclass(frozen=True)
class Output:
    """One table a producer writes: a facet (stamped with the common columns) or a source's table resource."""

    name: str
    kind: OutputKind | Literal["facet", "table"] = OutputKind.FACET
    id: tuple[str, ...] = ()  # the columns that make a facet row's `id`; one column is used as it is
    optional_id: tuple[str, ...] = ()  # the columns of `id` a row may lack: an empty part of its `id`
    origin: Origin = Origin.SOURCE  # stamped unless the producer writes its own `origin` column
    unhashed: tuple[str, ...] = ()  # columns `row_hash` leaves out: when a row was read, not what it says
    is_base: bool = False  # a base facet: one partition per source, rows carry `unit_id`

    def __post_init__(self) -> None:
        check_name(self.name, self.kind)
        if self.kind == OutputKind.FACET and not self.id:
            raise ValueError(f"facet {self.name} declares no id columns")
        if self.optional_id and not set(self.optional_id) < set(self.id):
            raise ValueError(f"facet {self.name}: optional id columns are some of several id columns")


@dataclass(frozen=True)
class ProducerSpec:
    id: str
    version: int
    outputs: tuple[Output, ...]
    cost: Cost = Cost.CPU

    def __post_init__(self) -> None:
        check_name(self.id, "producer")
        check_version(self.version)

    def output(self, name: str) -> Output:
        for o in self.outputs:
            if o.name == name:
                return o
        raise KeyError(f"producer {self.id} does not write {name}")
