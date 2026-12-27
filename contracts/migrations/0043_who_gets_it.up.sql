-- Who gets a trip's album besides the people whose trip it is.
ALTER TABLE almanac.trip ADD COLUMN readers uuid[] NOT NULL DEFAULT '{}';  -- others with an account who get it, as worked out last
-- A person's word for one trip. It stands above what was worked out.
CREATE TABLE almanac.trip_reader (
  trip_id text NOT NULL REFERENCES almanac.trip(id) ON DELETE CASCADE,
  user_id uuid NOT NULL,
  yes     boolean NOT NULL,
  said_by uuid NOT NULL,
  at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (trip_id, user_id)
);
-- Somebody without an account here. Immich has no place for a mail address of a face, so it is kept here, with the face it belongs to.
CREATE TABLE almanac.contact (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name         text NOT NULL,
  email        text NOT NULL,
  person_owner uuid,                         -- in whose Immich the face is
  person       uuid,
  said_by      uuid NOT NULL,
  at           timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX contact_email ON almanac.contact (lower(email));
-- One link for each guest and album, so that one can be ended without the others.
CREATE TABLE almanac.guest_link (
  id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  trip_id  text NOT NULL,                    -- no reference: the link lives in Immich as long as nobody ends it
  contact  uuid REFERENCES almanac.contact(id) ON DELETE SET NULL,
  name     text NOT NULL,                    -- as it was when the link was made
  email    text NOT NULL,
  upload   boolean NOT NULL,                 -- the guest may add photos
  album_id uuid,                             -- in Immich
  link_id  uuid,
  sealed   bytea,                            -- the address: whoever has it can open the album
  state    text NOT NULL DEFAULT 'asked' CHECK (state IN ('asked','made','ended')),
  subject  text, body text,                  -- the mail exactly as it was shown to whoever pressed send; null: no mail
  sent_at  timestamptz,
  said_by  uuid NOT NULL,
  at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX guest_link_one ON almanac.guest_link (trip_id, contact) WHERE state <> 'ended';
