"""The keys of a published file's own metadata, which a later run reads instead of a local record."""

META_PRODUCER = "minetl.producer"
META_VERSION = "minetl.producer_version"
META_INPUT = "minetl.input_hash"
META_CONTENT = "minetl.content_hash"
META_KIND = "minetl.kind"
META_FETCHED = "minetl.fetched_at"
META_SNAPSHOT = "minetl.snapshot"
META_SOURCES = "minetl.sources"  # source -> content hash of the statements a derived facet was built from
META_STEPS = "minetl.steps"  # source table -> input hash of the step whose rows a file of several steps holds
META_COLUMNS = "minetl.columns"  # mapping table -> column -> type, of the columns the statements were read from
META_PREVIOUS = "minetl.previous"  # content hashes of the earlier rows `site` read as memory
META_BASE = "minetl.base_hash"  # `site`'s input hash without those rows
META_SOURCE = "minetl.source"  # whose bodies a raw pack holds
META_TABLE = "minetl.table"  # the publisher's own name for a table
META_CRS = "minetl.crs"  # of a source table's geometry, as `EPSG:4283`; none: no geometry, or no one CRS is known
META_GEO = "geo"  # the same for readers of GeoParquet, whose name for it this is
META_KEY = "minetl.key_column"  # the column that names a row; none: `minetl.key_from` is `none`
META_KEY_FROM = "minetl.key_from"  # `states.KeyFrom`
META_TABLES = "minetl.tables"  # every resource decoded with a table, so a part is told from all
