-- Immich writes tags into a file beside the photo and reads them back; when two of those overlap, tags get lost. See almanac.heard, _settled.
ALTER TABLE almanac.written ADD COLUMN again smallint NOT NULL DEFAULT 0; -- how often lost tags were put back since these were chosen
