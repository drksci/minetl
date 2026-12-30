-- "INFERRED MINERAL RESOURCE 1,200 T": the category, and an amount of ore that is a mass or a volume by its unit.
WITH x AS (SELECT _row, regexp_extract(trim(regexp_replace(upper("Resource Ore"), '\s+', ' ', 'g')),
    '^((?:MEASURED|INDICATED|INFERRED|PROVED|PROBABLE)(?: - (?:MEASURED|INDICATED|INFERRED|PROVED|PROBABLE))* (?:MINERAL RESOURCE|ORE RESERVE))\s*(\d[\d.,]*)?\s*(T|M\*3|MM\*3|MT|T/VM)?\s*$',
    ['cat', 'n', 'u']) AS o FROM T)
SELECT _row, o.cat AS category,
       CASE WHEN o.u IN ('T', 'MT', 'T/VM') THEN nullif(o.n, '') END AS tonnes,
       CASE WHEN o.u IN ('T', 'MT', 'T/VM') THEN o.u END AS tonnes_unit,
       CASE WHEN o.u IN ('M*3', 'MM*3') THEN nullif(o.n, '') END AS volume,
       CASE WHEN o.u IN ('M*3', 'MM*3') THEN o.u END AS volume_unit
FROM x WHERE o.cat <> ''
