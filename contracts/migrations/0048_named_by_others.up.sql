-- Who named a face in somebody else's library. NULL: its owner did. Such a name shows here, but does not go into that person's Immich and
-- decides nothing about who was on a trip or who gets an album.
ALTER TABLE almanac.person_name ADD COLUMN said_by uuid;
