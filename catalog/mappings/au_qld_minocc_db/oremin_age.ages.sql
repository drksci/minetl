-- The older and the younger bound of the age, each a period's name and a number of millions of years.
SELECT SITE_NO, _row, v.item, v.age, v.ma, v.bound
FROM T, LATERAL (VALUES (1, "From Age", "From MA", 'from'), (2, "To Age", "To MA", 'to')) v(item, age, ma, bound)
WHERE v.age IS NOT NULL OR v.ma IS NOT NULL
