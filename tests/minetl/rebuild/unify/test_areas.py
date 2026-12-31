"""What is said of a step that fails."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from minetl.unify.areas import where

pytestmark = pytest.mark.fast


def _raised(fails: Callable[[dict[str, str]], str]) -> str:
    try:
        fails({})
    except KeyError as error:
        return where(error, ours=Path(__file__).parent)
    raise AssertionError("nothing was raised")


def _a_name_of_ours(said: dict[str, str]) -> str:
    return said["unit"]


def _a_word_of_a_publisher(said: dict[str, str]) -> str:
    word = "Wheal Example"
    return said[word]


def test_a_missing_key_is_named_where_our_line_writes_it() -> None:
    line = _a_name_of_ours.__code__.co_firstlineno + 1
    assert _raised(_a_name_of_ours) == f"KeyError 'unit' at test_areas.py:{line}"


def test_a_key_that_may_be_a_publisher_s_word_is_not_said() -> None:
    line = _a_word_of_a_publisher.__code__.co_firstlineno + 2
    assert _raised(_a_word_of_a_publisher) == f"KeyError at test_areas.py:{line}"
