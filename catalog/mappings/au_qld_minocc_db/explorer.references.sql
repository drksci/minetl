-- A title is written "EPM 1234": the publisher's code of its kind and its number. A company is keyed by its name.
SELECT _row, nullif(regexp_extract(upper(TENURE), '^\s*([A-Z]+)\s*\d+\s*$', 1), '') AS tenure_type,
       lower(nullif(regexp_extract(upper(TENURE), '^\s*([A-Z]+)\s*\d+\s*$', 1), ''))
           || '-' || regexp_extract(upper(TENURE), '^\s*[A-Z]+\s*(\d+)\s*$', 1) AS tenure,
       TENURE AS tenure_written,
       nullif(trim(regexp_replace(lower("Company Name"), '[^a-z0-9]+', '-', 'g'), '-'), '') AS company,
       "Company Name" AS company_written
FROM T
