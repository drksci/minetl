-- The tonnes that the class of the main commodity stands for, after its word: "<0.5", ">10 000", "0.5 - 5". A limit's
-- sign is the qualifier; a range is its two ends, `low` and `high`. The spaces that part thousands are taken out of one number.
WITH b AS (
    SELECT SITE_NO, _row, trim("Main Commodity Size") AS written,
           regexp_replace(trim(regexp_replace(trim("Main Commodity Size"), '^(VERY SMALL|SMALL|MEDIUM|LARGE|GIANT)(\s+|$)', '')),
                          '(\d) BILLION', '\1 000 000 000') AS band
    FROM T
), s AS (
    SELECT *, nullif(regexp_extract(band, '^[<>]'), '') AS qualifier,
           regexp_extract(trim(regexp_replace(band, '^[<>]', '')),
                          '^(\d[\d ]*(?:\.\d+)?)\s*(TONNES|TONNE|T|BARRELS)$', ['n', 'u']) AS one,
           regexp_extract(band, '^(\d[\d ]*(?:\.\d+)?)\s*-\s*(\d[\d ]*(?:\.\d+)?)\s*(TONNES|TONNE|T|BARRELS)$',
                          ['low', 'high', 'u']) AS two
    FROM b
)
SELECT SITE_NO, _row,
       CASE WHEN two.low = '' THEN written END AS written, qualifier,
       CASE WHEN two.low <> '' THEN NULL WHEN one.n <> '' THEN replace(trim(one.n), ' ', '')
            ELSE nullif(trim(regexp_replace(band, '^[<>]', '')), '') END AS amount,
       nullif(one.u, '') AS unit,
       nullif(replace(trim(two.low), ' ', ''), '') AS low, nullif(two.u, '') AS low_unit,
       CASE WHEN two.low <> '' THEN written END AS low_written,
       nullif(replace(trim(two.high), ' ', ''), '') AS high, nullif(two.u, '') AS high_unit,
       CASE WHEN two.low <> '' THEN written END AS high_written
FROM s
