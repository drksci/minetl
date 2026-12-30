-- A company report is written "CR 1234".
SELECT SITE_NO, _row, lower(replace(REFERENCE, ' ', '')) AS reference, REFERENCE AS written FROM T
