# Tasks

## 1. The review

- [x] 1.1 Read the source layer as built against its specs, and write `review.md`. Verify: every finding names a file and
      line and says what goes wrong in which situation, and what was not checked is said.
- [x] 1.2 Read the CocoIndex documentation and say of each capability whether it is used. Verify: the table in
      `review.md` has a row for each, and the pages read are listed.

## 2. The fixes

- [x] 2.1 An answer under a size cap that stops short is a transient failure. Verify:
      `test_large_bodies.py::test_an_answer_under_a_cap_that_stops_short_is_not_taken_for_the_whole` fails before and
      passes after.
- [x] 2.2 A source of rows alone is judged one body at a time. Verify:
      `test_quarantine.py::test_a_source_of_rows_alone_is_judged_one_body_at_a_time` fails before and passes after.

## 3. Left for the lead

- [ ] 3.1 Decide which recommendations of `review.md` become changes, and in what order (its last section lists them).
