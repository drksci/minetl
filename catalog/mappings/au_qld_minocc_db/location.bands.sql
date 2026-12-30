-- The tonnes that the class of the main commodity stands for, after its word: "<0.5", ">10 000", "0.5 - 5". A limit's
-- sign is the qualifier; a range stays as written. The spaces that part thousands are taken out of one number.
WITH b AS (
    SELECT SITE_NO, _row, trim("Main Commodity Size") AS written,
           trim(regexp_replace(trim("Main Commodity Size"), '^(VERY SMALL|SMALL|MEDIUM|LARGE|GIANT)(\s+|$)', '')) AS band
    FROM T
), s AS (
    SELECT *, nullif(regexp_extract(band, '^[<>]'), '') AS qualifier,
           regexp_extract(trim(regexp_replace(band, '^[<>]', '')),
                          '^(\d[\d ]*(?:\.\d+)?)\s*(TONNES|TONNE|T|BARRELS)$', ['n', 'u']) AS one
    FROM b
)
SELECT SITE_NO, _row, written, qualifier,
       CASE WHEN one.n <> '' THEN replace(trim(one.n), ' ', '') ELSE nullif(trim(regexp_replace(band, '^[<>]', '')), '') END
           AS amount,
       nullif(one.u, '') AS unit
FROM s
