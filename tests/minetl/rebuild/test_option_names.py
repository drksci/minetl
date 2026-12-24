"""Task 7.15, S2 cards spec "Options that mean the same are spelled the same".

An option's meaning is the request parameter its value ends up in. Every kind is built with a marked value in each of
its options and driven against a recording client; `MEANS` says what each protocol's parameter means. So two names for
one meaning are found from what the connectors send, not from how the options are called.

Not seen here: an option that never reaches a request by itself (a decoder's `format`, a halving floor, a list or a
model, a value passed through `extra` or `query_params`, one too constrained to take the mark), and a
meaning `MEANS` has wrong.
"""

from __future__ import annotations

import contextlib
import inspect
import json
import types
from typing import Any, cast, get_args

import pytest
from pydantic import ValidationError

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Options
from minetl.core.errors import ChangedShapeError, OptionsError
from minetl.core.http import HttpResponse
from minetl.runner import report_files as report_files  # registers the kind `ckan_files`

SHARED = {"page_size", "format", "where", "order_by"}
MEANS = {
    "resultRecordCount": "page_size",
    "count": "page_size",
    "limit": "page_size",
    "rows": "page_size",
    "where": "where",
    "fq": "where",
    "cql_filter": "where",
    "orderByFields": "order_by",
    "sortBy": "order_by",
    "f": "format",
    "outputFormat": "format",
    "q": "search",
    "typeNames": "feature type",
}
# The current pipeline's live edition reads ten `wfs` sources through this model. A rename would change their entry hash
# and ask their publishers again, and no alias is kept (D174), so these are renamed at the cutover (OPERATING.md).
HELD = {("wfs", "sort_by"), ("wfs", "output_format"), ("wfs", "cql_filter")}
# what each kind cannot be built without
NEEDS: dict[str, dict[str, Any]] = {
    "ckan": {"fields": {"record": {}, "file": {}}},
    "ckan_files": {"from": "xx_source"},
    "cog_grid_files": {"from": "xx_source"},
    "arcgis_image_windows": {"from": "xx_source"},
    "kml_link_files": {"from": "xx_source"},
    "cog_grid": {"tile": "{lat}{lon}.tif"},
    "file": {"format": "csv"},
    "wfs": {"type_name": "a:b"},
}
# one reply that every protocol can read as an empty answer
REPLY = json.dumps(
    {
        "fields": [{"name": "objectid", "type": "esriFieldTypeOID"}],
        "count": 0,
        "features": [],
        "numberMatched": 0,
        "type": "FeatureCollection",
        "success": True,
        "result": {"count": 0, "results": []},
        "pixelType": "F32",
        "pixelSizeX": 1,
        "maxImageWidth": 1,
        "maxImageHeight": 1,
        "capabilities": "Catalog",
        "extent": {"spatialReference": {"wkid": 3857}},
    }
).encode()


class Recorder:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def get(self, url: str, params: Any = None, **_: Any) -> HttpResponse:
        self.sent += [(k, str(v)) for k, v in cast("dict[str, object]", params or {}).items()]
        return HttpResponse(200, {}, REPLY)


def _models() -> dict[str, type[Options]]:
    return {kind: registry.options_model(kind) for kind in sorted(registry.kinds())}


def _marked(annotation: Any) -> str | int | None:
    """A value that can be told apart in a request, for an option that takes a string or a number."""
    types_ = get_args(annotation) if isinstance(annotation, types.UnionType) else (annotation,)
    if str in types_:
        return "zzmarked"
    return 28355 if int in types_ else None  # a real CRS code too: one kind builds a grid from its number


def _sent_as(kind: str, key: str, value: str | int) -> set[str]:
    """The request parameters that carry the option's value."""
    http = Recorder()
    spec = ConnectorSpec(
        source_id="xx_yy_names", kind=kind, url="https://x.test/a", options={**NEEDS.get(kind, {}), key: value}
    )
    context = ConnectorContext(http=cast("Any", http), staging=cast("Any", None))
    try:
        connector = cast("Any", registry.build(spec, context))
    except OptionsError:  # an option that does not take the mark (a one-character delimiter)
        return set()
    calls = [
        lambda: connector.probe(),
        lambda: connector.count(),
        lambda: list(connector.pages()),
        lambda: connector.items_at(145.0, -17.0),
    ]
    for call in calls:
        with contextlib.suppress(AttributeError, ChangedShapeError):  # a kind that has no such step
            call()
    return {param for param, sent in http.sent if str(value) in sent}


def test_no_two_kinds_name_one_meaning_differently() -> None:
    names: dict[str, set[tuple[str, str]]] = {}  # meaning -> the (kind, option) that send it
    for kind, model in _models().items():
        for name, field in model.model_fields.items():
            if (value := _marked(field.annotation)) is None:
                continue
            sent = _sent_as(kind, field.alias or name, value)
            assert sent <= MEANS.keys(), f"{kind}.{name} is sent as {sent - MEANS.keys()}: say in MEANS what that means"
            for param in sent:
                names.setdefault(MEANS[param], set()).add((kind, name))
            if name in SHARED:
                assert {MEANS[p] for p in sent} == {name}, f"{kind} accepts {name} and does not send it"

    other = {who for meaning, held in names.items() if meaning in SHARED for who in held if who[1] != meaning}
    assert other == HELD  # a new spelling fails, and so does an exception that is no longer needed
    for meaning in names.keys() - SHARED:
        assert len({name for _, name in names[meaning]}) == 1, f"{meaning}: {names[meaning]}"
    assert SHARED - {"format"} <= names.keys()


def test_an_option_two_kinds_have_is_declared_once() -> None:
    models = _models()
    declared: dict[str, set[type]] = {}
    held_by: dict[str, set[str]] = {}
    for kind, model in models.items():
        assert issubclass(model, Options), kind
        for name in model.model_fields:
            owner = next(c for c in reversed(model.__mro__) if name in inspect.get_annotations(c))
            declared.setdefault(name, set()).add(owner)
            held_by.setdefault(name, set()).add(kind)
    for name, kinds in held_by.items():
        if len(kinds) > 1:
            assert len(declared[name]) == 1, f"{name}: declared by {declared[name]}"


@pytest.mark.parametrize(
    ("kind", "key"),
    [
        ("ckan", "rows"),
        ("ckan", "fq"),
        ("arcgis_image", "item_where"),
        ("arcgis_image", "page_size"),
        ("cog_grid", "page_size"),
        ("file", "page_size"),
        ("ckan_files", "where"),
        ("ogc_api", "where"),
    ],
)
def test_an_old_spelling_and_an_option_a_kind_does_not_honour_are_refused(kind: str, key: str) -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        _models()[kind].model_validate({**NEEDS.get(kind, {}), key: 1})
