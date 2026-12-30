-- A title is keyed by the publisher's code of its kind, as `Explorer` writes it, and its number; a holder by its name.
SELECT SITE_NO, _row, trim("Tenure Type") AS type,
       CASE upper(trim("Tenure Type"))
           WHEN 'MINING LEASE' THEN 'ml' WHEN 'EXPLORATION PERMIT MINERAL' THEN 'epm'
           WHEN 'MINING CLAIM' THEN 'mc' WHEN 'MINERAL DEVELOPMENT LICENCE' THEN 'mdl'
           ELSE lower(trim("Tenure Type")) END || '-' || "Tenure Number" AS reference,
       concat_ws(' ', trim("Tenure Type"), "Tenure Number") AS written,
       nullif(trim(regexp_replace(lower("Principal Holder Name"), '[^a-z0-9]+', '-', 'g'), '-'), '') AS holder,
       "Principal Holder Name" AS holder_written
FROM T
