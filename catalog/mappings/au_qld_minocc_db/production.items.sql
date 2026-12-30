-- One row for each item of the memo: an amount and its unit, a commodity, the form it was sold in and a grade.
WITH s AS (SELECT _row, SITE_NO, "Start Year" AS starts, "End Year" AS ends, trim(regexp_replace(PRODUCTION, '\s+', ' ', 'g')) AS p FROM T),
m AS (SELECT _row, SITE_NO, starts, ends, list_filter(list_transform(string_split(
          regexp_replace(regexp_replace(p, '(^| )(\d[\d.,]*) (KG|T|A\$|KL|CM|M\*3)( |$)', '|\2 \3 ', 'g'),
                         '(\d[\d.,]*) (G/T|%|G/M\*3)( |$)', '\1 \2|', 'g'), '|'), lambda x: trim(x)),
          lambda x: x <> '') AS items FROM s),
i AS (SELECT _row, SITE_NO, starts, ends, unnest(items) AS it, generate_subscripts(items, 1) AS item FROM m),
g AS (SELECT *, regexp_extract(it,
          '^(?:(\d[\d.,]*) (KG|T|A\$|KL|CM|M\*3)(?: |$))?(.*?)(?: ?(\d[\d.,]*) (G/T|%|G/M\*3))?$',
          ['amount', 'unit', 'words', 'grade', 'grade_unit']) AS x FROM i)
SELECT SITE_NO, _row, item, starts, ends, nullif(x.amount, '') AS amount, nullif(x.unit, '') AS unit,
       nullif(x.grade, '') AS grade, nullif(x.grade_unit, '') AS grade_unit,
       nullif(regexp_extract(x.words, '(?:^| )(AGGREGATE / DECORATIVE AGGREGATE|ALLUVIAL CONCENTRATE|UPGRADED CONCENTRATE|METALLURGICAL ORE|BENEFICIATED ORE|DIMENSION STONE|CRUDE PETROLEUM|ROUGH GEMSTONE|CRUSHED ROCK|ALLUVIAL ORE|CONCENTRATE|PRECIPITATE|HAND SORTED|SPECIMEN|ABRASIVE|BULLION|UNKNOWN|OTHER|METAL|MATTE|PLATE|FINE|ORE)$', 1), '') AS form,
       nullif(trim(regexp_replace(x.words, '(?:^| )(AGGREGATE / DECORATIVE AGGREGATE|ALLUVIAL CONCENTRATE|UPGRADED CONCENTRATE|METALLURGICAL ORE|BENEFICIATED ORE|DIMENSION STONE|CRUDE PETROLEUM|ROUGH GEMSTONE|CRUSHED ROCK|ALLUVIAL ORE|CONCENTRATE|PRECIPITATE|HAND SORTED|SPECIMEN|ABRASIVE|BULLION|UNKNOWN|OTHER|METAL|MATTE|PLATE|FINE|ORE)$', '')), '') AS commodity,
       nullif(trim(regexp_replace(x.words, '(?:^| )(AGGREGATE / DECORATIVE AGGREGATE|ALLUVIAL CONCENTRATE|UPGRADED CONCENTRATE|METALLURGICAL ORE|BENEFICIATED ORE|DIMENSION STONE|CRUDE PETROLEUM|ROUGH GEMSTONE|CRUSHED ROCK|ALLUVIAL ORE|CONCENTRATE|PRECIPITATE|HAND SORTED|SPECIMEN|ABRASIVE|BULLION|UNKNOWN|OTHER|METAL|MATTE|PLATE|FINE|ORE)$', '')), '') AS named  -- stated as served: our term may be only close to it
FROM g
