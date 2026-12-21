"""The `rule` executor's evaluator: ordered rules from a facet declaration over a dict of facts, first match wins
(D134).

Conditions on a rule's `when` (all must hold): `equals`, `in`, `regex` (case-insensitive search), `not_regex`,
`all_in` (every
non-empty item of a list fact is in the set). A fact that is absent fails its condition. Used for document type and
file role;
the facet runner calls it for any facet that declares `kind: rule` with `rules`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast

from pydantic import BaseModel, ConfigDict


class Rule(BaseModel):
    model_config = ConfigDict(frozen=True)

    when: Mapping[str, Mapping[str, Any]] = {}  # fact -> {condition: operand}
    then: str
    basis: str = "rule"


class RuleSet(BaseModel):
    model_config = ConfigDict(frozen=True)

    rules: tuple[Rule, ...]
    default: str
    default_basis: str = "default"

    def decide(self, facts: Mapping[str, object]) -> tuple[str, str]:
        for rule in self.rules:
            if all(_holds(facts.get(fact), conds) for fact, conds in rule.when.items()):
                return rule.then, rule.basis
        return self.default, self.default_basis


def _holds(value: object, conds: Mapping[str, Any]) -> bool:
    if value is None or value == "" or value == ():
        return False
    for name, operand in conds.items():
        text = str(value)
        if name == "equals" and text != str(operand):
            return False
        if name == "in" and text not in {str(o) for o in operand}:
            return False
        if name == "regex" and not re.search(str(operand), text, re.I):
            return False
        if name == "not_regex" and re.search(str(operand), text, re.I):
            return False
        if name == "all_in":
            items = [str(i).lower() for i in cast("list[object]", value) if i]
            allowed = {str(o).lower() for o in operand}
            if not items or not all(i in allowed for i in items):
                return False
    return True
