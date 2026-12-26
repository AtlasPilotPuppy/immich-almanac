DROP TABLE almanac.alive;
ALTER TABLE almanac.watched DROP COLUMN since;
ALTER TABLE almanac.model_call DROP COLUMN work_id;
ALTER TABLE almanac.job DROP COLUMN work_id;
DROP TABLE almanac.work;
