-- What an admin chose for everybody on this server, over the settings file. One row.
CREATE TABLE almanac.instance (
  one  boolean PRIMARY KEY DEFAULT true CHECK (one),
  said jsonb NOT NULL,
  by   uuid,
  at   timestamptz NOT NULL DEFAULT now()
);
-- Of the input tokens of a call, those the provider still knew from the last one, which cost little.
ALTER TABLE almanac.model_call ADD COLUMN cached_tokens integer NOT NULL DEFAULT 0;
-- Names are no longer sent with the short question.
ALTER TABLE almanac.photo_score ALTER COLUMN names SET DEFAULT '{}';
