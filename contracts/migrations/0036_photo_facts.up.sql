-- What the choice was made from, for the page (icons, sorting) and for what is written back to Immich: kind, quality, feeling, occasion, owner.
ALTER TABLE almanac.trip_asset ADD COLUMN facts jsonb;
-- What Almanac wrote on photos in Immich (tags, stars), so that it can be brought up to date and taken away again without touching anything
-- a person wrote. done: false while it is being written.
CREATE TABLE almanac.written (
  asset_id uuid PRIMARY KEY,
  owner_id uuid NOT NULL,
  tags     text[] NOT NULL,
  stars    smallint,
  done     boolean NOT NULL DEFAULT false,
  at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX written_owner ON almanac.written (owner_id);
