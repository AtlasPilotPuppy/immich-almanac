-- Profiles, moments, answers and trips. Asset and user ids point into Immich's schema without foreign keys.
ALTER TABLE almanac.user_setting ADD COLUMN profile jsonb NOT NULL DEFAULT '{}';

CREATE TABLE almanac.moment (
  id          text PRIMARY KEY,        -- hash of the owner and the first photo
  owner_id    uuid NOT NULL,
  starts_at   timestamptz NOT NULL,    -- local time at the place, as Immich stores localDateTime
  ends_at     timestamptz NOT NULL,
  context     jsonb NOT NULL,          -- place, nearby places, local tags: what a model may be told
  sheet_sha   text,                    -- the contact sheet a person sees and a model gets
  upload      text NOT NULL DEFAULT 'waiting' CHECK (upload IN ('waiting','allowed','refused')),
  allowed_sha text                     -- the go-ahead covers this sheet only
);
CREATE INDEX moment_owner_idx ON almanac.moment (owner_id, starts_at);

CREATE TABLE almanac.moment_asset (
  moment_id text NOT NULL REFERENCES almanac.moment(id) ON DELETE CASCADE,
  asset_id  uuid NOT NULL,
  position  int NOT NULL,
  left_out  text,                      -- why the photo does not count: received, screenshot, maybe private
  PRIMARY KEY (moment_id, asset_id)
);
CREATE INDEX moment_asset_asset_idx ON almanac.moment_asset (asset_id);

-- Photos a person kept here. By photo, because a moment gets a new id when an earlier photo arrives.
CREATE TABLE almanac.refused_asset (
  asset_id uuid PRIMARY KEY,
  owner_id uuid NOT NULL
);

CREATE TABLE almanac.answer (
  moment_id  text NOT NULL REFERENCES almanac.moment(id) ON DELETE CASCADE,
  source     text NOT NULL,            -- a model's name in the settings, or 'person', which always wins
  answer     jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (moment_id, source)
);

CREATE TABLE almanac.trip (
  id          text PRIMARY KEY,
  members     uuid[] NOT NULL,         -- who sees the proposal and the album: all of them already see every photo
  source      text NOT NULL CHECK (source IN ('own','partners','album')),
  first_day   date NOT NULL,
  last_day    date NOT NULL,
  facts       jsonb NOT NULL,
  title       text,                    -- only what a person typed or approved; otherwise made from the facts
  description text,
  status      text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','approved','refused','published')),
  checked_at  timestamptz,             -- when sharing in Immich was last checked for an approved trip
  updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE almanac.trip_asset (
  trip_id  text NOT NULL REFERENCES almanac.trip(id) ON DELETE CASCADE,
  asset_id uuid NOT NULL,
  position int NOT NULL,
  PRIMARY KEY (trip_id, asset_id)
);

CREATE TABLE almanac.trip_moment (
  trip_id   text NOT NULL REFERENCES almanac.trip(id) ON DELETE CASCADE,
  moment_id text NOT NULL REFERENCES almanac.moment(id) ON DELETE CASCADE,
  PRIMARY KEY (trip_id, moment_id)
);
