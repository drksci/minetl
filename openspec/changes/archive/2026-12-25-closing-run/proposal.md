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
- A Hub that is away (no answer, or a server error) is treated as a 429 already was: publishing pauses, the sources wait
  and none is said to fail, the run tries once more at its end, and one `publish` row says why. One failed commit does not
  show whose fault it is: the next is tried, and when that gets through the failure is put down to the sources of the
  first; a second failure in a row ends the sending. So a source that the Hub never takes keeps no other back when it is
  sent in a commit of its own. Those that share its commit wait with it, and two such commits in a row keep back all that
  come after: nothing is lost, a person is asked for after a day, and no source is known to do this. Accepted as it is.
- A hold is released only by a run that builds what it held back.
- A fetch that reaches the time cap with nothing received is a failure like any other: it is counted, waited for and shown.
- The requirement on `--no-publish` (4) is corrected, and the code stays: a body cleared here has its only copy in the
  published dataset, and without it the source could not be decoded.
- `OPERATING.md` lists every difference the audit found between the design and what is built.

Left as it is, and said here: `status` says `live` of a source whose table was decoded anew by `--no-publish`, until the
next ordinary run sends it, and of one with a row from the future until the next run asks for it; what a check row is
about is read from the start of its message, since a row has no field for its stage; `status` reads whole columns to
count rows without a geometry; a `run` that starts in the instant `status` looks whether one is working says that another
is; and a publish that failed is forgotten once the same source's stored file was damaged and mended, until the next ordinary
run tries it again.

## Impact

`src/minetl/runner/{cycle,fill,publish,status,__main__}.py`, tests under `tests/minetl/rebuild/`, `openspec/specs/landing`,
`docs/minetl/rebuild/{OPERATING,README,PLAN}.md`. The frozen pipeline uses none of these.
