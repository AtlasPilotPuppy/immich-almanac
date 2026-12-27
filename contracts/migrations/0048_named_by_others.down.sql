DELETE FROM almanac.person_name WHERE said_by IS NOT NULL;
ALTER TABLE almanac.person_name DROP COLUMN said_by;
