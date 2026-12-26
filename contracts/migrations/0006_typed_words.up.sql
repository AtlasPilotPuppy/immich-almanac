-- Whether a person wrote the title or text. Words that were only accepted are let go again when an approval is undone.
ALTER TABLE almanac.trip ADD COLUMN typed boolean NOT NULL DEFAULT false;
