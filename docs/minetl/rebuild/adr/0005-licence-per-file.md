# ADR 0005: Licence is a property of each file, not of a dataset

**Status:** accepted, 2026-12-23 (D173).
**Not legal advice;** two questions are flagged for the owner below.

**Context.** The owner ruled out a dataset or namespace per licence. Sources carry different licences,
and OpenStreetMap (ODbL, share-alike on derived databases) is now the one source of place names.

**Decision.** Each source declares its licence (SPDX id) and attribution. Because base facets are
partitioned by source, each file has one licence, stamped in its Parquet metadata and in the manifest. Each
row also carries `licence`. A derived facet's licence is computed from its inputs by a small table in the
catalogue (the most restrictive wins; share-alike propagates) and validated at load. OSM-derived rows are
written only to their own facet files. Bytes that may not be redistributed use storage mode `reference`
or `never`: the blob row is published, the bytes are not. The dataset card lists licences per source.

**Flagged for the owner.** (1) Whether a link facet that holds only ids, a confidence and a distance to an
OSM place is a derived database under ODbL. The design keeps such facets in separate files either way.
(2) Whether publishing files under several licences in one Hugging Face dataset needs a statement on the
card beyond the per-file stamps; Hugging Face has one licence field per repository.

**Amended by D177 (2026-12-23).** Bytes are held only when the publisher's terms rule out redistribution. Where no
licence is stated, the file, the manifest and the card say so.

**Consequences.** A consumer can select files by licence from `manifest.json`.
