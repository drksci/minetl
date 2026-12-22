# ADR 0002: The published data is the only memory

**Status:** proposed, 2026-12-23. **Decision number:** assigned by the lead at merge.

**Context.** Owner: the source data and the structured dataset are the product; prefer idempotency and as
little durable application state as possible; fault tolerance is asking again. CocoIndex's memo is scoped
to a component and stored in a local LMDB directory whose portability is undocumented.

**Decision.** There is no result cache, no status table, no watermark store and no queue. Every content
output is a facet row or a blob with a blob row, stamped with `producer`, `producer_version` and
`input_hash`. Before a non-free producer runs, the engine reuses published rows with the same three
values. A source's memory is its latest snapshot. Holds are recomputed each run; a person's acceptance is
a line in the source YAML. Engine state, leases, scratch and staging are transient.

**Alternatives.** A content-addressed result store beside the facets (an earlier draft of this plan;
rejected by the owner because it holds content outside the model). Source state tables (more to keep
consistent with the data they describe).

**Consequences.** Every step must be idempotent. Losing local state costs a lookup. History must be
explicit (`row_status`, history files), because nothing else remembers. Reuse costs a range read of three
columns per partition.
