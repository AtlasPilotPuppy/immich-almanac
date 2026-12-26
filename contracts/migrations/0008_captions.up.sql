-- What is written about a trip: one row for each occasion, key picture and album text, and what each writer made of it.
CREATE TABLE almanac.caption (
  id        text PRIMARY KEY,
  trip_id   text NOT NULL REFERENCES almanac.trip(id) ON DELETE CASCADE,  -- the journey or trip it was made for
  part_id   text NOT NULL,           -- the chapter, day or trip it belongs to
  kind      text NOT NULL CHECK (kind IN ('occasion','photo','album')),
  position  int NOT NULL,            -- in time order
  moments   text[] NOT NULL,         -- all must still be allowed when anything is sent
  photos    uuid[] NOT NULL,         -- shown in the picture, in order; empty for text only
  owners    uuid[] NOT NULL,         -- whose data it carries, for consent
  builds_on text[] NOT NULL,         -- captions that must be written first
  card      jsonb NOT NULL,          -- the facts, with people as P1, P2
  people    jsonb NOT NULL,          -- P1 -> name. Never sent
  sha       text                     -- the picture that is sent
);
CREATE INDEX caption_trip ON almanac.caption (trip_id, kind, position);
CREATE TABLE almanac.caption_text (
  caption_id text NOT NULL REFERENCES almanac.caption(id) ON DELETE CASCADE,
  variant    text NOT NULL,          -- writer and context, such as terra or terra-thin
  answer     jsonb NOT NULL,         -- as written, names still P1, P2
  problems   text[] NOT NULL DEFAULT '{}',  -- what the check found; not empty: plain facts are shown instead
  verdict    text CHECK (verdict IN ('right','wrong','dull')),
  better     boolean,                -- preferred when two were shown side by side
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (caption_id, variant)
);
