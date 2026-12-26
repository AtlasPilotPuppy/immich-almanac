-- Which photos an answer was made from. Empty: not known, so it is never used where that matters (shared albums).
ALTER TABLE almanac.answer ADD COLUMN photos uuid[] NOT NULL DEFAULT '{}';
