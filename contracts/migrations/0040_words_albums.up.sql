-- What a trip was called before somebody changed it, so that it can be put back.
CREATE TABLE almanac.trip_words (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  trip_id     text NOT NULL REFERENCES almanac.trip(id) ON DELETE CASCADE,
  title       text NOT NULL,
  description text NOT NULL DEFAULT '',
  said_by     uuid,                          -- who had written them; null: Almanac
  until       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX trip_words_trip ON almanac.trip_words (trip_id, id DESC);
-- A person's word on whether an album of theirs belongs to a journey. No reference: a journey that is cut anew gets another id, the word stays.
CREATE TABLE almanac.trip_album (
  trip_id  text NOT NULL,                    -- the whole journey, never a part of it
  album_id uuid NOT NULL,                    -- in Immich
  linked   boolean NOT NULL,
  said_by  uuid NOT NULL,
  at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (trip_id, album_id)
);
