-- A reference written "BR 1234", as a key of that register.
SELECT SITE_NO, _row, 'br' || nullif(regexp_extract(upper(REFERENCE), '^\s*BR\s*0*(\d+)\s*$', 1), '') AS reference,
       REFERENCE AS written
FROM T
