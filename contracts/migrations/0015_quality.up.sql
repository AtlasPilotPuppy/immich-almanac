-- What was measured on this server about a photo. measured: with which version of the method.
CREATE TABLE almanac.quality (
    asset_id uuid PRIMARY KEY,
    measured smallint NOT NULL,
    said     jsonb NOT NULL
);
-- Photos a person is asked to judge: one, or the frames of one burst. guess: what the server thought, to compare with later.
CREATE TABLE almanac.quality_task (
    id          text PRIMARY KEY,
    user_id     uuid NOT NULL,
    position    integer NOT NULL,
    photos      uuid[] NOT NULL,
    guess       jsonb NOT NULL,
    answer      jsonb,
    answered_at timestamptz
);
CREATE INDEX ON almanac.quality_task (user_id, position);
