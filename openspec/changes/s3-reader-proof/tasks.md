# Tasks

**After the cutover** (review of sprint 2, ruling 8, `docs/minetl/rebuild/SPRINTS.md`): no table the app reads comes
from this change, and its measurement wants the iMac to itself.

## 1. Part A: cheap path

- [ ] 1.1 List what is already fetched on the iMac; choose the sample; fetch what is missing by the D83 route only. Verify: counts printed; no request outside the route.
- [ ] 1.2 Inspect the DOCX, PDF and `Report_Main` JSON of each report and answer the design's questions with counts. Verify: table in `measurements.md` of this change.
- [ ] 1.3 Read text by tier, run the usability check, score five pages per report against the scan, time it. Verify: share of usable pages per tier and reports per hour in `measurements.md` of this change; go/no-go for part A written down.

## 2. Runtime

- [ ] 2.1 Check free disk and existing tools on the iMac; install Colima and Lima binaries under `~/minetl-runs/tools`. Verify: `colima version`; nothing written outside `~/minetl-runs` and `~/.colima`.
- [ ] 2.2 Start Colima with the limits in the design through `~/bin/imac-build`. Verify: `docker run --rm hello-world`. If not working in 30 minutes, stop, use the Hugging Face Job fallback and record the cost.

## 3. Measurement

- [ ] 3.1 Write the answer file for the sample before running any backend. Verify: committed with the script.
- [ ] 3.2 Write the Dockerfile (`net`, `doc`) and `scripts/reader_proof.py`; run backends A and B. Verify: both columns of the table filled, or the failure recorded verbatim.

## 4. Decision and cleanup

- [ ] 4.1 Opus applies the rule, writes the choice into `adr/0006` and the measured rows into the change's design. Verify: U3 and U9 are no longer marked unconfirmed, or the stop is reported.
- [ ] 4.2 Stop Colima; prune only images tagged `minetl`; record disk use. Verify: `colima status` reports stopped.
