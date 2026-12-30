"""The derived producers `run` builds after the sites, declared here and nowhere else (design of s4-document-text).

A producer is a pure function in `producers/`, a module here with its `steps`, and one entry in `REGISTRY` (with its
module's name on the import above it). `run` builds the entries in order, `publish_facets` publishes their
facets, and the cards describe them. Its facets and their columns are described, as every facet is, in
`catalog/minetl/rebuild/facets.yaml`; without that nothing is published.

What a producer is given and how it is declared: `reader.py`.
"""

from __future__ import annotations

from minetl.runner.derived import blobs, history, links, text
from minetl.runner.derived.reader import Registered

REGISTRY: tuple[Registered, ...] = (  # in build order; `run` stays last: it is made when anything before it changed
    Registered(links.EXTENT, (), links.extent_steps),
    Registered(links.RESOLVE, ("statement", "site"), links.link_steps),
    Registered(text.READ_TEXT, (), text.document_steps),
    Registered(text.CHUNK_TEXT, (text.READ_TEXT.id,), text.chunk_steps),
    Registered(blobs.BLOB, (), blobs.blob_steps),
    Registered(blobs.BLOB_ORIGIN, (), blobs.origin_steps),
    Registered(history.RUN, (), history.run_steps),
)
