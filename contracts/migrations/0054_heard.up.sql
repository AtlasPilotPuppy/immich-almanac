-- What people change in Immich, and what Almanac makes of it. See almanac.heard.
CREATE TABLE almanac.heard (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  key         text NOT NULL UNIQUE,            -- what was changed, once: the photo or trip, and which thing about it. The last change stands
  trip_id     text,                            -- of the album, or a trip with this photo
  asset_id    uuid,
  owner_id    uuid,                            -- whose photo or album it is
  what        text NOT NULL CHECK (what IN ('album','title','description','stars','like','print','words','liked','comment')),
  now         jsonb NOT NULL,                  -- as it is in Immich
  by          uuid,                            -- who did it; empty if Immich does not tell
  state       text NOT NULL DEFAULT 'open' CHECK (state IN ('open','taken','ignored','undone')),
  before      jsonb,                           -- as it was here, to put it back
  answered_by uuid,                            -- empty: counted by itself
  at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX heard_trip_idx ON almanac.heard (trip_id);
CREATE TABLE almanac.last_seen (               -- of each photo of an album: what Immich said the last time
  asset_id uuid PRIMARY KEY,
  stars    smallint,
  liked    boolean NOT NULL,
  words    text NOT NULL,
  print    boolean NOT NULL
);
ALTER TABLE almanac.written ADD COLUMN words text; -- the caption that was put into the empty description. '': a person's words are there. NULL: not tried
