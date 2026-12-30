# ADR 0011: Which records are one thing is decided by our own rules and one ordered join

**Status:** accepted by the architect, 2026-12-28, in the change `unify-layer` (design section 6), which the owner
approved that day.

**Context.** Records of several publishers describe one mine. CocoIndex's `resolve_entities` takes names only (read in
its documentation and source). Splink gives probabilities, and a probability cannot be explained to a reader or kept
still when a source is added.

**Decision.** Every candidate pair is a `link` row with its method: an erratum, a publisher's own statement, place and
name, place alone, a model's answer to a mention. One function joins them in a total order (the later key space's
number, method, confidence, distance, ids) by union-find. A pair found by a rule is refused when it would put two
records of one key space into one thing; a correction or a publisher's statement is not. A thing's id is the id of
its first record, by the order in which key spaces joined (`catalog/key_spaces.yaml`).

**What is ours, and why.** The rules, the order and the refusals. No library we found gives a result that does not
depend on the order of work and that ends no id when a source is added.

**Measured.** No id ended and no record moved over 11 key spaces, each added last in turn (review). 10 million
records and 5.1 million pairs: 19.4 s and 1.38 GB (milestone 0, synthetic).

**Consequences.** A method's confidence is its measured precision on golden pairs. Splink may be tried as one more
proposer of pairs and never decides.
