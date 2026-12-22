# ADR 0004: The publish check is the commit; one version integer per facet

**Status:** proposed, 2026-12-23. **Decision number:** assigned by the lead at merge.

**Context.** The baseline had a lease per partition with compare-and-set and a global schema version.
Hugging Face offers compare-and-set only on a commit (`create_commit(parent_commit=…)`); bucket writes are
conditional only through an S3 gateway.

**Decision.** An edition commit names the parent head it planned against and fails if the head moved; the
runner then re-plans. Leases, when a second machine is added, are advisory files with a time limit. Each
facet has one integer version in its path; a breaking change builds `v<N+1>/` beside `v<N>/` and the
edition names the version of each facet. Add-only data may be committed in batches during a run; the
edition is one commit.

**Alternatives.** A lease store with conditional writes (a dependency for no gain in safety). A dataset-wide
version (one breaking facet rebuilds everything).

**Consequences.** Two runners can never publish conflicting editions. A stale runner wastes work, not data.
No migration scripts exist.
