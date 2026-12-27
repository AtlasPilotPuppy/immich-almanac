-- Once Immich's own tables have shown the album, only they say who may see these photos: when it is gone from there, the sharing is over.
ALTER TABLE almanac.lent ADD COLUMN seen_at timestamptz;
