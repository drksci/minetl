# ADR 0013: A mapping is blocks of rows, and our own code writes their queries

**Status:** accepted by the architect, 2026-12-28, in the change `unify-layer` (design section 4). **The size is the
owner's to agree again:** the owner agreed to "about 200 lines" of our own; the estimate after milestone 0 is about 440.

**Context.** A mapping has to say, for every column, what it means, who said so and why a column was left out, and
some tables must be reshaped first. The framework's way is a plain function a source. Milestone 0 converted the 36
real mappings: rows and queries gave today's values; the first closed list did not hold them all; 17 tables need a
query's result beside their plain rows.

**Decision.** A table's mapping is one or more blocks. A block is an optional DuckDB query, the record its rows are
about, and a row for each column. Rows state facts of a closed list (19 keys, 10 parts, 7 reasons) and hold no
expression. A query reshapes and may not name a property or a term of ours. Every stored column is set aside with a
reason, has a row, or is read by a query, or the load fails.

**What is ours, and why.** The writer of a block's query (about 260 lines), the pydantic model of the list and its
loader (90), the check that every column is read (40), and `map_table` (50). Rows can be shown on a card, undone one
at a time and scored one at a time; a function or a query alone cannot.

**Alternatives.** A function a source: 36 today, more lines in all, nothing to show or to undo by column. SQL alone,
written by a model: it needs a table of rows beside it to hold who said what. linkml-map: its model is not stable and
its SQL backend handles renames only.

**Consequences.** A fact is added to the list only by a change to the design, when many tables need it and a query
would be worse; otherwise the answer is a query. Milestone 0's script is run again with the final list (task 0.2).
