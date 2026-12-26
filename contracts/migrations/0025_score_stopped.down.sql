DELETE FROM almanac.photo_score WHERE stopped_by IS NOT NULL; ALTER TABLE almanac.photo_score DROP COLUMN stopped_by;
