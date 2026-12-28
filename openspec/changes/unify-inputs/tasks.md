# Tasks

- [x] 1.1 `blob` and `blob_origin` from the stored snapshots. Check: one file under two listings is one `blob` and two origins; an unfetched file has no SHA-256; a second run writes nothing.
- [x] 1.2 Count, for each kind, the stored answers that describe columns; the counts go in the pull request. Then `described` for those kinds. Check: read back from a file; a source whose answers say nothing has no field metadata.
- [x] 1.3 The order of an Access table. Check: the rows are in the order of `mdb-export`.
- [x] 1.4 `catalog/key_spaces.yaml` and its loader. Check: every key space a mapping names has one line and one own source; adding one adds a line at the end.
- [x] 1.5 The documents. Check: `openspec validate --all --strict`.
