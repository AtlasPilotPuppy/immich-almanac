DELETE FROM almanac.trip WHERE kind IN ('chapter','day');
DROP INDEX almanac.trip_parent;
ALTER TABLE almanac.trip DROP COLUMN kind, DROP COLUMN parent;
