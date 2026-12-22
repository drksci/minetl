# ADR 0008: Seven new packages beside the frozen pipeline; one vocabulary

**Status:** proposed, 2026-12-23. **Needs the lead's decision** (PLATFORM.md forbids new top-level
packages without one). **Decision number:** assigned by the lead at merge.

**Decision.** New packages under `src/minetl/`: `contracts` (rank 0), `store` (1), `landing` (2),
`producers` (3), `engine` (4), `harness` (4), `runner` (5). Only `landing` touches a publisher; only
`engine` imports `cocoindex`; only `store` knows a storage vendor. The frozen pipeline is not changed or
renamed; it is deleted at cutover. The rebuild's vocabulary is GLOSSARY.md and the rules of NAMING.md
section 1, enforced by the catalogue loader and the contracts tests.

**Names changed from the baseline, and why.** field → property (a source may hold only blobs; *column* is
kept for the physical one). table of a source → resource (covers files and rasters). edge → link (edge
also means the network edge). derivation → origin (the existing column). absence → missing. wave → run.
release → edition (the existing word). fragment → staging file. worker and profile → runner.
connector → adapter (in new code only).

**Kept.** `minetl-source`, `minetl-facets`, *source*, *facet* and every name in the existing ontology: no
alternative was clearly better, and keeping the ontology's names keeps the S1 comparison a plain equality.

**Structural note, separate from naming.** `origin` has three values where the thread asked for five
(observed, mapped, derived, inferred, estimated). The three are kept because the column exists and is
published; mapped against observed, and estimated against inferred, are recoverable from the producer.
