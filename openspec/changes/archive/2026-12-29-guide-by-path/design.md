# Design: guide-by-path

- **One home for each topic.** Another page that needs it says one sentence and links.
- **What stays generated:** connectors, settings, limits, commands, the base class and the reasons. They are written from code, and change
  only with it. What comes from the data (the model as it is today, sources, tables, counts) is on the live page.
- **A read and a fill.** The reader's answer never waits. A request is one row, keyed by the cell, so a repeat changes nothing. The next run
  takes the rows that a rule of mode `request` covers, within its limit. A request without a known caller is taken by free producers
  only. How the row is written from a website belongs to the serving layer, a change of its own.
- **Not taken:** a queue, leases, or a fill inside the request. They were dropped for good reasons in `unify-layer` and stay dropped.
