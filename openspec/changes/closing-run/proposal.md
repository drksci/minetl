# Proposal

**Approved by the architect, 2026-12-25,** under the owner's delegation of 2026-12-24. Part of milestone M8.

## Why

The second of the two audits before layer 1 is closed read how a run goes and what `status` says, and compared what
is built with what was agreed. Five faults and an incomplete list of differences block closing. Each fault was shown
with fake publishers; two are also in the real store's status or log.

1. `run --no-publish` wrote over the news that a stored file is damaged: `status` said `live` with a file missing.
2. `status` blamed a 429 of the Hub for facets that a lost connection kept back.
3. A Hub that cannot be reached at the start of a run stopped the run, though no publisher was the matter; at its end it cost
   the summary.
4. `run --no-publish` can read the published dataset, for a stored file that was cleared here after it was published.
5. `run --no-publish --accept` said that a hold was released, and the next run held the source again.

Found with them, and mended here: `run --offline` wrote over a failed publish; a server that gives nothing until the
time cap was never failing; a run row from a time that has not come stopped a source; a misspelt name was ignored; four
fetches side by side may hold 8 GB of scratch, and the run asked for 5 GB free.

## What Changes

- What a run that sends nothing may say of a source is decided in one place, for `--offline` and `--no-publish` alike.
- The two requests a run makes of the Hub for itself go through one function: when the Hub cannot be reached it says so
  and the run goes on.
- A hold is released only by a run that builds what it held back.
- A fetch that reaches the time cap with nothing received is a failure like any other: it is counted, waited for and shown.
- The requirement on `--no-publish` (4) is corrected, and the code stays: a body cleared here has its only copy in the
  published dataset, and without it the source could not be decoded.
- `OPERATING.md` lists every difference the audit found between the design and what is built.

Left as it is, and said here: `status` says `live` of a source whose table was decoded anew by `--no-publish`, until the
next ordinary run sends it; and what a check row is about is read from the start of its message, since a row has no field for
its stage.

## Impact

`src/minetl/runner/{cycle,fill,__main__}.py`, tests under `tests/minetl/rebuild/`, `openspec/specs/landing`,
`docs/minetl/rebuild/{OPERATING,README,PLAN}.md`. The frozen pipeline uses none of these.
