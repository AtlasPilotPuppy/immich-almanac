-- A journey may have chapters (where people stayed) and big days. Each is a proposal of its own.
ALTER TABLE almanac.trip ADD COLUMN kind text NOT NULL DEFAULT 'trip' CHECK (kind IN ('trip','journey','chapter','day')),
  ADD COLUMN parent text;  -- the journey; no reference, so a chapter somebody decided on outlives a journey that changed
CREATE INDEX trip_parent ON almanac.trip (parent);
