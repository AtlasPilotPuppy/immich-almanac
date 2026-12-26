-- Who said yes to an album: it is made with their key and in their account, also when it is a trip only their partner took.
ALTER TABLE almanac.trip ADD COLUMN approved_by uuid;
-- What the decision model thinks: how much an occasion will matter in ten years (0-3), and how well a text holds up.
ALTER TABLE almanac.caption ADD COLUMN weight real;
ALTER TABLE almanac.caption_text ADD COLUMN judged jsonb;
