-- How much an occasion matters by the word of a person, 0 to 3, instead of what was weighed after its text was written.
CREATE TABLE almanac.moment_weight (
  moment_id text PRIMARY KEY REFERENCES almanac.moment(id) ON DELETE CASCADE,
  weight    real NOT NULL CHECK (weight BETWEEN 0 AND 3),
  said_by   uuid NOT NULL,
  said_at   timestamptz NOT NULL DEFAULT now()
);
