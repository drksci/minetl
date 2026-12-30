-- A reference written "ERMS 1234", as a key of that register.
SELECT SITE_NO, _row, 'erms' || nullif(regexp_extract(upper(REFERENCE), '^\s*ERMS\s*0*(\d+)\s*$', 1), '') AS reference,
       REFERENCE AS written
FROM T
