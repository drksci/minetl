# Trace

A map says a mine is 230 m deep. Who says so? This follows the number down to the bytes that a government server sent, and checks that they have
not changed since.

<!-- figure: trace -->

## Run

<!-- example: trace -->

## Method

1. **The value.** `site` has companion columns for every value. `depth_m__statement_id` names the statement it was taken from.
2. **The statement.** It names the table, row and column. Its `origin` is `derived`, because the publisher never gave the depth as a number: the rule
   `dimensions_v1` read it out of a sentence.
3. **The row.** The source table has the publisher's own words, unchanged.
4. **The bytes.** The response is stored as it was served. Its SHA-256 is worked out again and compared with the one recorded when it was fetched.

## Next

- Try another site: every `id` in `site` works in the same way, though a source with files that may not be passed on stops at step 3.
- What is recorded beside each value is in [lineage](../data.md#lineage).
