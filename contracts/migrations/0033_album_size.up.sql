-- An album holds the best of a trip, not everything that is good. short: this photo is in the album at its present size; the other good
-- ones wait behind it. size: how many a person wants, or empty for the number Almanac works out.
ALTER TABLE almanac.trip ADD COLUMN size integer CHECK (size > 0);
ALTER TABLE almanac.trip_asset ADD COLUMN short boolean NOT NULL DEFAULT true;
