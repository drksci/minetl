## ADDED Requirements

### Requirement: A sample has the number of pages asked for
For a source that is not a collection, `land <source> --units N` SHALL read the first N pages, or all of them where there are fewer. A page is as large as the entry's `page_size` says, or as the connector's own where the entry sets none.

#### Scenario: The entry sets no page size
- **WHEN** `land` is run with `--units 3` on a paged source whose entry sets no `page_size`
- **THEN** three pages are fetched
