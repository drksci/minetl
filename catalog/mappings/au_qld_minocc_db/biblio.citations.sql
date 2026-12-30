-- A report is written "BR 1234".
SELECT SITE_NO, _row, lower(replace(REFERENCE, ' ', '')) AS reference, REFERENCE AS written FROM T
