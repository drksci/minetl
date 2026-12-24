# Design

## Context

See proposal.md for the reasons. The readers are the existing connectors behind `ConnectorAdapter`
(`s1-first-table/design.md`). Only quarantine had a real choice in it; the other fixes are small rules of a reader.

## Goals / Non-Goals

**Goals:** a page that cannot be read costs its own rows and nothing else; a source that reads is not parsed twice.

**Non-Goals:** quarantine for collections. `decode_files` already records an unreadable file as a row that says so.

## Decisions

- **Quarantine happens after a failed decode, not while fetching** (`landing/quarantine.py`), so a source that reads
  is parsed once. It commits a child snapshot: a quarantined unit has two records, the body served and after it the
  last readable one. Each body of rows is parsed alone with its `aux` requests; other parts with the readable rows;
  `aux` itself is never quarantined. The alternative, parsing each body as it arrives, would parse every good source
  twice.

## Risks / Trade-offs

- Unit keys are still page positions, so a kept page covers what it covered when it was fetched. If rows have moved
  since, a duplicate id fails the decode, but a gap would not show.
- A first page that was never readable leaves its rows absent; the run says how many units are quarantined.
