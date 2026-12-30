# ADR 0007: A runner that exits; the iMac first; no server

**Status:** accepted, 2026-12-23 (D173). The schedule was dropped by the owner the same day: runs are started by hand.

**Context.** The owner asked for a daemon that runs anywhere on free tiers and needs no babysitting.
Creating a Docker Space now needs a paid plan; Hugging Face Jobs need prepaid credit; Cloudflare
Containers need the paid Workers plan.

**Decision.** The runner is `minetl run`, started by hand, exiting when done. Nothing stays up. One Dockerfile (`net`, `doc`) for anywhere else: Hugging Face Jobs as
the fallback (about $1 a month at 3 hours a day), Cloud Run Jobs for a burst. Reads never materialise; there is
no `serve`; a reader's request for work is a claim taken by the next run (who may leave one: D182). On the iMac, containers run
under Colima, started for the job and stopped after.

**Alternatives.** A resident process (something to keep alive). An inline fill endpoint on a scale-to-zero
host (a moving part for work that should already have been done procedurally).

**Consequences.** On-request work waits for the next run. Recovery is the next start.
