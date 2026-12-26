-- The very sheets a person had allowed when a caption was laid out: {moment: hash}. Another sheet needs another go-ahead.
ALTER TABLE almanac.caption ADD COLUMN sheets jsonb NOT NULL DEFAULT '{}';
UPDATE almanac.caption c SET sheets = COALESCE((SELECT jsonb_object_agg(m.id, m.sheet_sha) FROM almanac.moment m
  WHERE m.id = ANY(c.moments) AND m.upload='allowed' AND m.allowed_sha = m.sheet_sha), '{}');
