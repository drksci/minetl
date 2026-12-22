"""The one error of the contracts: a name, path or key that breaks a rule of NAMING.md."""

from __future__ import annotations


class ContractError(ValueError):
    """A value does not obey the naming and contract rules; the message names the value and the rule."""
