-- One VACUUM FULL for the store table of the gateway. It writes the live rows
-- to new files, with the TOAST table and the indexes, and drops the old files.
-- VERBOSE gives the counts that rewrite.sh reads. It shows no row.
SELECT format('VACUUM (FULL, VERBOSE) %I.%I', schemaname, tablename)
FROM pg_catalog.pg_tables
WHERE tablename = 'secret_store_entries'
ORDER BY schemaname
\gexec
