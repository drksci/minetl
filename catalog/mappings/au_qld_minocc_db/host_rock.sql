-- Each of the three cells is "unit; age; rock"; an empty part is no value.
SELECT SITE_NO, _row, item, parts[1] AS unit, parts[2] AS age, parts[3] AS lithology
FROM (SELECT SITE_NO, _row, v.item, string_split(trim(v.cell), ';') AS parts
      FROM T, LATERAL (VALUES (1, "Host Rock 1"), (2, "Host Rock 2"), (3, "Host Rock 3")) v(item, cell))
WHERE len(parts) = 3
