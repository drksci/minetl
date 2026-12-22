# ADR 0003: Staging files and DuckDB compaction, partitioned by source

**Status:** proposed, 2026-12-23. **Decision number:** assigned by the lead at merge.

**Context.** CocoIndex v1 has no Parquet, fsspec or Hugging Face target, and its custom target interface
batches per component, not per output file. The baseline partitioned every facet by coarse H3.

**Decision.** A component writes one small staging Parquet file through the built-in file target.
Compaction (DuckDB for the merge and sort, pyarrow for the write with content-defined chunking) merges
the partition's published rows with new staging rows into sorted GeoParquet, and moves rows that left to
a history file. Base facets are partitioned by source; derived spatial facets by H3 cell.

**Alternatives.** A custom `TargetHandler` writing Parquet (more code against an interface that does not
fit). H3 partitions for base facets (several sources writing one file; licence mixed within a file).

**Consequences.** One writer and one licence per file. Spatial reads use sort order, bbox and row-group
statistics inside a source's files. Compaction is the one place that decides layout.
