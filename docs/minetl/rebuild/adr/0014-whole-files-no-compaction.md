# ADR 0014: Whole files through the built-in target; ADR 0003's reason is corrected

**Status:** accepted by the architect, 2026-12-28, in the change `unify-layer` (design section 10). It corrects
ADR 0003 for the Unify layer; ADR 0003 stands for what is built until `runner/compact.py` is deleted (task 3.7).

**Context.** ADR 0003 chose staging files and a compaction step because the custom target "batches per component,
not per output file". The review measured the grain instead: a component a row took about an hour and 16 GB for 2.5
million rows; a component a table, or a bounded part of one, took about 3 minutes and 3 GB.

**Decision.** A step's unit is a table, a part of a table, an area or a slice of an area, never a row. Each writes
whole Parquet files through the built-in file target. There is no compaction and no history file. Staging remains
only for statements by area, between the join and the choice. A run publishes in one commit: files are sent first
(`preupload_lfs_files`), then one `create_commit` names them all.

**What is ours.** The files go through the file target, DuckDB and the Hub's own calls. Two things are ours:

- The process of a step or a slice, which gives its memory back when it ends: CocoIndex has a subprocess runner for its
  GPU functions only.
- Looking for a lost file before a run, and then asking CocoIndex for a full reprocess: on a memo hit the file target
  does not look whether the file is there.

**Consequences.** The 99 files of `MAX_FILES` are a limit of our own and do not bind this layer; the Hub's are 25,000
LFS files a commit. That a commit of 500 files behaves as documented is tried in task 0.6, not assumed.
