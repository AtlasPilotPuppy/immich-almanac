-- a photo taken of printed photographs, such as the page of an old album
ALTER TABLE almanac.moment_asset ADD COLUMN print boolean NOT NULL DEFAULT false;
