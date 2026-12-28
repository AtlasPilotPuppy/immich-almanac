-- A trip that is not over yet, and an album that grows with it.
ALTER TABLE almanac.trip ADD COLUMN open_until date,      -- not everybody has been home since: it counts as under way until this day
  ADD COLUMN live boolean NOT NULL DEFAULT false,         -- its album takes in the best new photos by itself until the trip is over
  ADD COLUMN wrote_at timestamptz,                        -- when a run, or somebody on the page, had it written about last
  ADD COLUMN wrote_open boolean NOT NULL DEFAULT false;   -- that was before it was over
UPDATE almanac.trip t SET wrote_at=now() WHERE parent IS NULL AND EXISTS (SELECT 1 FROM almanac.caption c JOIN almanac.caption_text x ON x.caption_id = c.id WHERE c.trip_id = t.id);
