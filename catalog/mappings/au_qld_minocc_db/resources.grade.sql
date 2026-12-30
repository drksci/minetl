-- One row for each item of `Commodity Grade`: an amount, its unit and the publisher's word of the commodity.
WITH s AS (SELECT _row, trim(regexp_replace("Commodity Grade", '\s+', ' ', 'g')) AS p FROM T),
m AS (SELECT _row, list_filter(list_transform(string_split(
          regexp_replace(p, '(^| )(\d[\d.,]*) (%|G/T|G/M\*3|KG/M\*3|L/T|PPM|MG/L)( |$)', '|\2 \3 ', 'g'), '|'), lambda x: trim(x)),
          lambda x: x <> '') AS items FROM s),
i AS (SELECT _row, unnest(items) AS it, generate_subscripts(items, 1) AS item FROM m),
g AS (SELECT *, regexp_extract(it, '^(?:(\d[\d.,]*) (%|G/T|G/M\*3|KG/M\*3|L/T|PPM|MG/L)(?: |$))?(.*)$', ['amount', 'unit', 'words']) AS x FROM i)
SELECT _row, item, nullif(x.amount, '') AS amount, nullif(x.unit, '') AS unit,
       nullif(trim(x.words), '') AS commodity,
       nullif(trim(x.words), '') AS named  -- stated as served: our term may be only close to it
FROM g
