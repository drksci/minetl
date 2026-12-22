# ADR 0001: Fetching happens outside CocoIndex; the engine starts at stored bytes

**Status:** proposed, 2026-12-23. **Decision number:** assigned by the lead at merge.

**Context.** The baseline made CocoIndex watch publishers. CocoIndex v1 has no retry API, no per-host
rate limit, and deletes the target states of components that are no longer mounted, which is wrong for an
append-only store filled by partial and trickle runs.

**Decision.** `landing` is plain async Python around the existing connectors and `services/http`, with
`stamina` for retry and `aiolimiter` per host. It writes unit bodies by SHA-256 and a snapshot. CocoIndex
receives a list of units with their hashes and never does network I/O.

**Alternatives.** A custom CocoIndex source with a memo-state protocol per watermark kind (more code, and
landing would be reconciled). A second ingestion framework (ruled out by the owner).

**Consequences.** Retry, politeness and the D83 ladder live in one place. The engine's memo key for a unit
is its hash. A pin is simply a small raw store. Leaving CocoIndex later does not touch fetching.
