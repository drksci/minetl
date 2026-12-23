# Design

## Context

`file` is one address and one body (`connectors/file.py`). A collection is many files, listed from stored tables
(`connectors/kind.py`, `Collection`).

## Decision to make

A KML with `NetworkLink` elements is a listing that is itself served, like a STAC catalogue: `units` can yield the
document and then each linked file, and `parse` can join them. *Unconfirmed:* how many files there are and how deep the
links go; one `check` of the stored first document settles it.

```python
def units(self, get: Get) -> Iterable[Unit]: ...   # the document, then a unit for each link of it
```
