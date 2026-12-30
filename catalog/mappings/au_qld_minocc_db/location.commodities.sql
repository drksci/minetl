-- One row for each commodity of the list, such as "Au(vs) Cu": the letters before a mark are the publisher's code.
-- A code that the list repeats is said once.
SELECT SITE_NO, _row, i AS item, regexp_extract(word, '^[A-Za-z]+') AS code, word
FROM (SELECT SITE_NO, _row, trim(trim(x), '"') AS word, i
      FROM (SELECT SITE_NO, _row, unnest(regexp_split_to_array(trim("All Commodities"), '\s+')) AS x,
                   generate_subscripts(regexp_split_to_array(trim("All Commodities"), '\s+'), 1) AS i
            FROM T))
WHERE regexp_extract(word, '^[A-Za-z]+') <> ''
QUALIFY row_number() OVER (PARTITION BY _row, upper(regexp_extract(word, '^[A-Za-z]+')) ORDER BY i) = 1
