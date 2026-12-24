# ADR 0009: Fetching happens inside CocoIndex; the permanent store is written by our commit

**Status:** accepted by the architect, 2026-12-24, in the change `cocoindex-sources`. Supersedes ADR 0001. Built
(`cocoindex-sources` groups 2 to 5).

**Context.** ADR 0001 kept fetching outside CocoIndex. It was written without the CocoIndex skill, and part of it does
not hold: CocoIndex has a rate limiter, an item's version is an ordinary argument, and only what a program declares is
deleted. The owner's intent is that connectors are CocoIndex custom sources on one standard base. Six experiments on
cocoindex 1.4.0 (2026-12-24) showed that finished units are skipped after a kill, that files which are not declared are
never touched, and that an update cannot be stopped by cancelling it.

**Decision.** Each unit of a source, a page or a file, is fetched in a memoised CocoIndex component. A page returns the
next page (`use_mount`); the files of a collection are mounted side by side (`mount_each`). CocoIndex tracks one small
record for each unit, in the work folder. The body is written beside it, undeclared, and our existing commit writes the
permanent store after the update. A listing of no units, where the last whole fetch had some, raises before
anything is mounted. The time cap works in the one getter every request passes, and state is not opened again while a request is in flight.

**What stays ours, and why.** The connector base: CocoIndex has no connector interface to inherit, and the owner asked for
one standard base. The HTTP client's pauses, back-off and `Retry-After`: CocoIndex has no retry for a fetch function.
The store commit: it exists already.

**Why a page has a record too.** `use_mount` could return the bodies of a page, but `mount_each` returns nothing, so the
files of a collection need records whatever a page does. One pattern for both is worth more than the records it would
save (the architect, 2026-12-24, `fetch-integrity`).

**Alternatives.** The permanent store as a CocoIndex target, through a connector of ours that never deletes (more code,
and it would rebuild the commit). Fetching left outside (the least risk, but it is not what the owner intended, and we
keep our own resume code).

**Consequences.** The listing thread and the resume folder are gone, and the page cache is the frozen pipeline's alone until the cutover. Fetching depends on CocoIndex; kinds,
the client and `check` do not import it. Each unit costs about 0.4 seconds in the engine, mostly inside the host's
pause. The published data stays the only memory (ADR 0002): a lost work folder costs requests at most. An upgrade of
CocoIndex is taken only when the tests of the experiments pass. With bodies read by one source at a time, ten sources
take about 19% more memory than one, against a limit of 20% (`MEASUREMENTS.md`).
