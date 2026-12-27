-- Each person's Immich key, for making albums in their name. sealed: encrypted with a secret that is not in the database, so a copy of the
-- database alone opens nothing.
CREATE TABLE almanac.immich_key (
  user_id  uuid PRIMARY KEY,
  sealed   bytea NOT NULL,
  may      text[] NOT NULL,
  added_at timestamptz NOT NULL DEFAULT now()
);
