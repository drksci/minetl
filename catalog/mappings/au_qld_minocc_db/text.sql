-- One row a site and a kind of text. The publisher cuts a long text at 254 characters, in the middle of a word:
-- nothing follows a piece that long, and a space follows a shorter one. The pieces are in the order served.
SELECT SITE_NO, "Type of Text" AS kind, "Type of Text" AS publisher_kind,
       string_agg(TEXT || CASE WHEN length(TEXT) = 254 THEN '' ELSE ' ' END, '' ORDER BY _ord) AS text,
       arg_min(_row, _ord) AS _row
FROM T
GROUP BY SITE_NO, "Type of Text"
