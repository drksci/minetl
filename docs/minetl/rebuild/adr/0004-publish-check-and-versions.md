# ADR 0004: The publish check is the commit, and the commit is the version

**Status:** accepted, 2026-12-23 (D173); versions in paths and editions removed the same day (D174).

**Context.** The baseline had a lease per partition with compare-and-set and a global schema version.
Hugging Face offers compare-and-set only on a commit (`create_commit(parent_commit=…)`); bucket writes are
conditional only through an S3 gateway.

**Decision.** A commit names the parent head it planned against and fails if the head moved; the
runner then re-plans. Leases, when a second machine is added, are advisory files with a time limit. The
version of a dataset is its commit: a breaking change rebuilds the tables and replaces them in one commit,
at the same paths. Add-only data may be committed in batches during a run; the facets are one commit, with
`manifest.json` listing their hashes.

**Alternatives.** A lease store with conditional writes (a dependency for no gain in safety). A version
folder per facet (old layouts kept for readers nobody has).

**Consequences.** Two runners can never overwrite each other. A stale runner wastes work, not data.
No migration scripts exist.
