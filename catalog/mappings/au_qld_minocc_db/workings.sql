-- One row a site and a type of working. Each column is "Y" (there is one), 0 (stated that there is none) or a count.
-- `item` is the column: two of them, `DREDGING` and `GULLY_RAKING`, are one term of ours.
SELECT SITE_NO, _row, v.item, v.type, v.type AS column_present, v.type AS column_count,
       upper(trim(v.written)) = 'Y' OR try_cast(v.written AS BIGINT) > 0 AS present,
       try_cast(v.written AS BIGINT) AS count, v.written
FROM T, LATERAL (VALUES
    (1, 'OPEN_CUT', OPEN_CUT), (2, 'UNDERGROUND_WORKINGS', UNDERGROUND_WORKINGS), (3, 'SHAFTS', SHAFTS),
    (4, 'ADIT', ADIT), (5, 'STOPES', STOPES), (6, 'INCLINED', INCLINED), (7, 'DECLINE', "DECLINE"), (8, 'PITS', PITS),
    (9, 'TRENCHES', TRENCHES), (10, 'INSITU', INSITU), (11, 'SURFACE_WORKINGS', SURFACE_WORKINGS),
    (12, 'DREDGING', DREDGING), (13, 'GULLY_RAKING', GULLY_RAKING)
) v(item, type, written)
WHERE upper(trim(v.written)) = 'Y' OR regexp_full_match(trim(v.written), '\d+(\.0+)?')
