"""The scene stage of a dossier names a working once: a bracket that repeats the name in the plan's lettering goes."""

from __future__ import annotations

import pytest

from minetl.requests.handlers.dossier_build import plain_name


@pytest.mark.parametrize(
    ("given", "plain"),
    [
        ("1 Level (1/LEVEL)", "1 Level"),
        ("Old 3 Level (OLD 3/LEVEL)", "Old 3 Level"),
        ("2A Level (2A/LEVEL)", "2A Level"),
        ("collapsed drive below 1 Level (R.L. ~5106 ft)", "collapsed drive below 1 Level (R.L. ~5106 ft)"),
        ("Great Adventure Open Cut (west lobe)", "Great Adventure Open Cut (west lobe)"),
        ("4110 winze (No. 2 level)", "4110 winze (No. 2 level)"),
        ("Main shaft", "Main shaft"),
        ("(R.L. ~5092 ft)", "(R.L. ~5092 ft)"),
    ],
)
def test_a_bracket_that_only_repeats_the_name_is_dropped(given: str, plain: str):
    assert plain_name(given) == plain
