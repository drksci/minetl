# Friction notes

One line each: what, how long, cause, what was done, smallest fix. Deleted when resolved.

- jj cannot run on the iMac: jj 0.48 needs git 2.42 or later and the machine has Apple git 2.39. 3 minutes. Fell back to one git worktree per worker (`~/minetl-runs/rebuild-w1`, `-w2`) sharing one environment through `PYTHONPATH=src`. Fix: `sudo port install git` (owner), then a fresh colocated clone.
- `~/bin/imac-build` queue: the 22-source comparison waited about 7 minutes behind a dossier run. Cause: one turn at a time on a slow disk. Done: pin-only work in the meantime. No fix needed.
- A shallow single-branch clone does not create `origin/<branch>` on `git fetch origin <branch>`. 2 minutes. Fix: fetch with an explicit refspec, or clone with `--no-single-branch`.
- The ArcGIS connector needs the layer's metadata to decode, and the old store never kept it. Found by the first no-network parse. Done: every request a connector makes while listing is stored as an `aux` unit and replayed (`landing/transport.py`).
- The comparison cannot start at page bodies: the old store kept decoded tables only. Done: the harness imports those tables; the landing half is proven on recorded responses and a live pin.
- The fast tier grew by about 8 s: one whole run on the fake layer (catalogue vocabularies and three engine stages). Two further run tests are in the slow tier. Fix if it grows: a session-scoped catalogue fixture.
- `stamina` and `aiolimiter` were planned and are not used: the existing HTTP client already retries, backs off and paces per host, and a second retry layer would multiply attempts. PLAN.md section 10 L2 still lists them as verified; they are added only if a native async adapter needs them.
