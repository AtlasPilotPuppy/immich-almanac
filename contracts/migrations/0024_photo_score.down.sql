DROP TABLE almanac.photo_score, almanac.watched;
DELETE FROM almanac.photo_mark a USING almanac.photo_mark b WHERE a.asset_id = b.asset_id AND (a.said_at, a.said_by) < (b.said_at, b.said_by);
ALTER TABLE almanac.photo_mark DROP CONSTRAINT photo_mark_pkey, ADD PRIMARY KEY (asset_id);
