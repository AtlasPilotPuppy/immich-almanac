-- One piece of work an admin asked for on the page: sort, show the price, wait for a yes, send. See almanac.work.
CREATE TABLE almanac.work (
  id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  asked_by  uuid,                              -- NULL: by itself
  since     date NOT NULL,                     -- trips that began from this day on
  until     date,                              -- and before this one
  people    uuid[] NOT NULL,
  steps     text[] NOT NULL,                   -- score, label, write
  way       text NOT NULL DEFAULT 'now' CHECK (way IN ('now','later')),
  look      boolean NOT NULL,                  -- a person looks at each contact sheet before it is sent
  told      text[] NOT NULL DEFAULT '{}',      -- the providers the page named when somebody said yes
  limit_usd numeric(10,2),
  state     text NOT NULL DEFAULT 'sorting' CHECK (state IN ('sorting','ready','sending','paused','done','stopped')),
  done      jsonb NOT NULL DEFAULT '{}',       -- how far it is, and the price that was shown
  problem   text,
  asked_at  timestamptz NOT NULL DEFAULT now(),
  went_at   timestamptz,
  ended_at  timestamptz
);
CREATE UNIQUE INDEX work_one_at_a_time ON almanac.work ((true)) WHERE state IN ('sorting','ready','sending','paused');
ALTER TABLE almanac.job ADD COLUMN work_id bigint REFERENCES almanac.work(id);
ALTER TABLE almanac.model_call ADD COLUMN work_id bigint REFERENCES almanac.work(id);
CREATE INDEX job_work_idx ON almanac.job (work_id) WHERE work_id IS NOT NULL;
CREATE INDEX model_call_work_idx ON almanac.model_call (work_id) WHERE work_id IS NOT NULL;
ALTER TABLE almanac.watched ADD COLUMN since date;  -- how far back this library was sorted
-- The processes behind the page say here that they are running.
CREATE TABLE almanac.alive (
  name  text PRIMARY KEY,
  about jsonb NOT NULL DEFAULT '{}',
  at    timestamptz NOT NULL DEFAULT now()
);
