-- Every named face, kept here too. Immich forgets names when its people are made anew, and gives everybody another id. Never leaves the server.
CREATE TABLE almanac.known_face (
  owner_id uuid NOT NULL,
  person   uuid NOT NULL,                    -- Immich's person, as it is or as it was last
  name     text NOT NULL,
  look     real[] NOT NULL,                  -- the average of Immich's face vectors
  photos   integer NOT NULL,
  picture  bytea,                            -- Immich's small picture of the face
  gone     boolean NOT NULL DEFAULT false,   -- Immich has no such person any more, and nobody alike without a name
  at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, person)
);
-- Whether somebody without an account is offered an album: chosen already on each trip, asked about, or not at all. Nothing is sent by that alone.
ALTER TABLE almanac.contact ADD COLUMN send text NOT NULL DEFAULT 'ask' CHECK (send IN ('yes','ask','no'));
-- Mails to people with an account, about an album they have. The address is Immich's and is not kept.
CREATE TABLE almanac.album_mail (
  trip_id text NOT NULL,
  user_id uuid NOT NULL,
  subject text NOT NULL, body text NOT NULL,  -- exactly as they were shown to whoever pressed send
  sent_at timestamptz,
  said_by uuid NOT NULL,
  at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (trip_id, user_id)
);
