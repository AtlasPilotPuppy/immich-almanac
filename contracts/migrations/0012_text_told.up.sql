-- What the writer of each text had been told. A text written with names is not given to another writer once names are off.
ALTER TABLE almanac.caption_text ADD COLUMN names boolean NOT NULL DEFAULT true;  -- not known: assume the most
ALTER TABLE almanac.caption_text ADD COLUMN signs boolean NOT NULL DEFAULT true;
