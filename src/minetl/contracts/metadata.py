"""The keys of a published file's own metadata, which a later run reads instead of a local record."""

META_PRODUCER = "minetl.producer"
META_VERSION = "minetl.producer_version"
META_INPUT = "minetl.input_hash"
META_CONTENT = "minetl.content_hash"
META_KIND = "minetl.kind"
META_FETCHED = "minetl.fetched_at"
META_SNAPSHOT = "minetl.snapshot"
META_SOURCES = "minetl.sources"  # source -> content hash of the statements a derived facet was built from
META_COLUMNS = "minetl.columns"  # mapping table -> column -> type, of the columns the statements were read from
META_PREVIOUS = "minetl.previous"  # content hashes of the earlier rows `site` read as memory
META_BASE = "minetl.base_hash"  # `site`'s input hash without those rows
