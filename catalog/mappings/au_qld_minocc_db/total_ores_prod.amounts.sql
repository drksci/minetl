-- One row for each commodity's total, where there is one; cassiterite (CST) is counted as a concentrate.
SELECT _row, v.what, CASE WHEN v.what = 'CST' THEN v.what END AS form, v.amount, v.unit
FROM T, LATERAL (VALUES ('AU', AU, "Au units"), ('AG', AG, "Ag units"), ('CU', CU, "Cu units"), ('PB', PB, "Pb units"),
                    ('ZN', ZN, "Zn units"), ('CO', CO, "Co units"), ('CST', CST, "Cst units")) v(what, amount, unit)
WHERE v.amount IS NOT NULL
