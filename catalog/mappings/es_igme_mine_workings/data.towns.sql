-- The town of a row, keyed by its province and its name: ten names stand in more than one province.
SELECT Codigo_roca, _row, concat_ws(' / ', nullif(trim(Provincia), ''), trim(Municipio)) AS town,
       trim(Municipio) AS name
FROM T
WHERE trim(Municipio) <> ''
