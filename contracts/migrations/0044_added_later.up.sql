-- Photos somebody added to an album after Almanac made it: a guest through a link, or a person with an account who was not one of the trip's
-- people. They are scored and picked like all others, but the texts that were written stay until a person wants them written anew.
CREATE TABLE almanac.late_photo (
  asset_id uuid PRIMARY KEY,
  trip_id  text NOT NULL,                    -- whose album it was added to
  owner_id uuid NOT NULL,                    -- in whose library it is: a guest's photo is in that of the album's owner
  how      text NOT NULL CHECK (how IN ('link','album','mine')),  -- mine: its owner says they took it, so it is no guest's
  told     boolean NOT NULL DEFAULT false,   -- a person wants it labelled and written about too
  at       timestamptz NOT NULL              -- when it was added
);
CREATE INDEX late_photo_owner ON almanac.late_photo (owner_id);
CREATE INDEX late_photo_trip ON almanac.late_photo (trip_id);
ALTER TABLE almanac.trip_moment ADD COLUMN late boolean NOT NULL DEFAULT false;  -- nothing but such photos: not labelled, not written about
