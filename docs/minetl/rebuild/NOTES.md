# Friction notes

One line each: what, how long, cause, what was done, smallest fix. Deleted when resolved.

- jj cannot run on the iMac: jj 0.48 needs git 2.42 or later and the machine has Apple git 2.39. 3 minutes. Fell back to one git worktree per worker (`~/minetl-runs/rebuild-w1`, `-w2`) sharing one environment through `PYTHONPATH=src`. Fix: `sudo port install git` (owner), then a fresh colocated clone.
- The fast tier grew by about 8 s: one whole run on the fake layer (catalogue vocabularies and three engine stages). Two further run tests are in the slow tier. Fix if it grows: a session-scoped catalogue fixture.
- Xet uploads hang on the iMac (`hf_xet` stops right after it gets its token; seen twice, 50 s and 200 s with no byte sent, 2026-12-23). Plain LFS works: `HF_HUB_DISABLE_XET=1` for `publish`. Fix: try again with a newer `hf_xet`; Xet would send only changed chunks of large tables.
- Work on the iMac waits on its disk, not its processor. A 1 GB RAM disk for `TMPDIR` took the fast tier from 108 s to 11 s, and one shared ssh connection (`ControlMaster`) a call from 1.4 s to 0.2 s. The RAM disk is gone after a restart: `diskutil erasevolume HFS+ minetl-ram $(hdiutil attach -nomount ram://2097152)`.
- A collection reads its whole chain of snapshots at each batch and each table part at each decode: nothing at 3,000 files (about 30 batches), quadratic at all 84,000 (about 1,200). Fix before the full set: keep the chain read once a run, and compare parts by one listing.
- After milestone 1: `au_qld_gsq_reports` (1.9 GB) is fetched whole whenever any record changed. CKAN can be asked for the records with a newer `metadata_modified`, with the count to catch deletions.
