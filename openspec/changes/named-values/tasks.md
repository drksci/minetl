# Tasks

The wording is as it was when these tasks stood in `s1-first-table`: a number 7.x inside it is the old id, mapped in
`docs/minetl/rebuild/OPERATING.md`.

## 1. One name for a value with a meaning

- [x] 1.1 (owner, 2026-12-24) No bare strings for values with a meaning, in the rebuild's packages (`runner`, `landing`, `engine`, `producers`, `store`, `harness`, `contracts`): 82 comparisons with a string literal were counted on 2026-12-24, among them run statuses (`held`, `ok`, `failed`, `landed`), the states of `status`, row kinds (`run`, `check`, `table`, `facet`), stages, parts, and error classes compared as text although `ErrorClass` exists. Each becomes a `StrEnum` or constant in `contracts`, used everywhere; published values do not change. Connector kinds compared by name in `runner` (`arcgis`, `ckan`, `ogc_api`, `file`) are replaced by a property the connector class declares, so `runner` names no kind. Verify: a fast test scans those packages' syntax trees and fails on a comparison, `match` case or keyword argument that uses a string literal where a declared enum or constant has that value; every published file is byte for byte as before.
  Done: `tests/minetl/rebuild/test_named_values.py` (the syntax trees, its own planted forms, the lists of the
  `docs.json` schema). Bytes: one scripted run of the fake publishers on the base and on this change, with the same
  clock and code version and one publisher at a time: 134 of 134 files of the store and both datasets identical.
