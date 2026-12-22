# ADR 0007: A scheduled runner that exits; the iMac first; no server

**Status:** proposed, 2026-12-23. **Decision number:** assigned by the lead at merge.

**Context.** The owner asked for a daemon that runs anywhere on free tiers and needs no babysitting.
Creating a Docker Space now needs a paid plan; Hugging Face Jobs need prepaid credit; Cloudflare
Containers need the paid Workers plan.

**Decision.** The runner is `minetl run`, started by a schedule (launchd every 15 minutes on the iMac),
exiting when done. Nothing stays up. One Dockerfile (`net`, `doc`) for anywhere else: Hugging Face Jobs as
the scheduled fallback (about $1 a month), Cloud Run Jobs for a burst. Reads never materialise; there is
no `serve`; a reader's request for work is a claim taken by the next run. On the iMac, containers run
under Colima, started for the job and stopped after.

**Alternatives.** A resident process (something to keep alive). An inline fill endpoint on a scale-to-zero
host (a moving part for work that should already have been done procedurally).

**Consequences.** Latency of on-request work is the schedule interval. Recovery is the next start.
