-- One row for each item of `all_commodities`, such as Au(vs);Ag(s): the letters are the publisher's code of the
-- commodity, and the mark in brackets its code of the size.
SELECT site_no, _row, i AS item,
       regexp_extract(x, '^\s*([A-Za-z]+)', 1) AS code,
       regexp_extract(x, '\(([a-z]+)\)', 1) AS mark
FROM (SELECT site_no, _row, unnest(string_split(all_commodities, ';')) AS x,
             generate_subscripts(string_split(all_commodities, ';'), 1) AS i
      FROM T)
WHERE regexp_extract(x, '^\s*([A-Za-z]+)', 1) <> ''
