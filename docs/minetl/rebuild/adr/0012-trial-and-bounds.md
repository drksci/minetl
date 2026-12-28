# ADR 0012: A proposed change is tried to one side and used only inside bounds

**Status:** accepted by the architect, 2026-12-28, in the change `unify-layer` (design section 5), which the owner
approved that day.

**Context.** The owner asked that mappings and the vocabulary adapt by themselves. A model's proposal can be wrong,
and CocoIndex converges declared outputs: it knows nothing of a trial, a bound or an undo.

**Decision.** Every change to a mapping or to the vocabulary, whoever proposed it, is one `change` row. It is built to
one side with CocoIndex itself, counted by SQL against the bounds of the design, and applied whole or left waiting
with its figures. A change that later fails is taken back by an `undo` row. Terms that judge access or safety, pinned
names and money beyond a rule's limit are never changed by the loop.

**What is ours, and why.** `trial`, `settle` and the bounds. The framework has no counterpart, and without them
"automatic" would mean unchecked.

**Alternatives.** A person approves each change: what the owner asked to be rid of. A pull request for each change:
a merge and a build for every column.

**Consequences.** The bounds are figures in the design, set from measured errors and changed there. The history, the
version and the weekly digest are the `change` table, and nothing else.
