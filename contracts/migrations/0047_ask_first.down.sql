DELETE FROM almanac.same_face WHERE waiting <> '{}';
ALTER TABLE almanac.same_face DROP COLUMN waiting;
