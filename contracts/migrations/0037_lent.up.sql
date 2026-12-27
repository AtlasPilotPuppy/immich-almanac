-- Photos of somebody who was there but did not put them into a shared album. On a server that wants it, an admin says yes for them, and Almanac
-- makes that album in Immich with their own key. Until Immich's own tables show it, this row says who may see these photos.
CREATE TABLE almanac.lent (
  id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL,
  members  uuid[] NOT NULL,           -- with whom it is shared
  title    text NOT NULL,
  photos   uuid[] NOT NULL,
  state    text NOT NULL DEFAULT 'asked' CHECK (state IN ('asked','made','back')),
  album_id uuid,                      -- in Immich, once it is made
  asked_by uuid NOT NULL,
  at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX lent_owner ON almanac.lent (owner_id);
-- A run that got its yes, and waits for this moment.
ALTER TABLE almanac.work ADD COLUMN starts_at timestamptz;
