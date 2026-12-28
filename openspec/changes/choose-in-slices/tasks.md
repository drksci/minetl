# Tasks

Not to be started before the architect approves the proposal. Built with milestone 2 of `unify-layer`.

## 1. Slices

- [ ] 1.1 `choose` takes an area and a slice; the number of slices is the area's things over the limit, rounded up. Check: a fixture gives the same rows in one slice and in three.
- [ ] 1.2 The area's files are put together from its slices and sorted as before. Check: the files are byte for byte those of one slice.
- [ ] 1.3 `memory_limit` and a spill folder on every DuckDB step. Check: an architecture test.
- [ ] 1.4 Milestone 2's real areas. Check: peak memory of each step is in the run's row and under 3 GB.
