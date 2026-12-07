-- The schema a database was built with: one line per migration, using the LATEST successful run of each
-- (a repeatable R__ file can appear several times in flyway_schema_history; only its current checksum counts).
-- Used by scripts/backup_db.ps1 (written next to the dump) and scripts/restore_db.ps1 (must match to restore).
SELECT coalesce('V' || version, 'R') || ' ' || script || ' ' || checksum
FROM (
    SELECT DISTINCT ON (script) version, script, checksum
    FROM flyway_schema_history
    WHERE success AND type <> 'SCHEMA'
    ORDER BY script, installed_rank DESC
) latest
ORDER BY script COLLATE "C";
