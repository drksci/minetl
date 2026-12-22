# Friction notes

One line each: what, how long, cause, what was done, smallest fix. Deleted when resolved.

- jj cannot run on the iMac: jj 0.48 needs git 2.42 or later and the machine has Apple git 2.39. 3 minutes. Fell back to one git worktree per worker (`~/minetl-runs/rebuild-w1`, `-w2`) sharing one environment through `PYTHONPATH=src`. Fix: `sudo port install git` (owner), then a fresh colocated clone.
- The fast tier grew by about 8 s: one whole run on the fake layer (catalogue vocabularies and three engine stages). Two further run tests are in the slow tier. Fix if it grows: a session-scoped catalogue fixture.
