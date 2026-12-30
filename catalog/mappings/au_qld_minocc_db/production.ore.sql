-- The ore of a period, such as "120 T" or "40 M*3": a mass or a volume by its unit.
WITH x AS (SELECT _row, regexp_extract(upper("Ore Amount"), '^\s*(\d[\d.,]*)?\s*(T|TONNES|M\*3|M\*3/D|ML)\s*$',
                                       ['n', 'u']) AS o FROM T)
SELECT _row,
       CASE WHEN o.u IN ('T', 'TONNES') THEN nullif(o.n, '') END AS tonnes,
       CASE WHEN o.u IN ('T', 'TONNES') THEN o.u END AS tonnes_unit,
       CASE WHEN o.u NOT IN ('T', 'TONNES') THEN nullif(o.n, '') END AS volume,
       CASE WHEN o.u NOT IN ('T', 'TONNES') THEN nullif(o.u, '') END AS volume_unit
FROM x
