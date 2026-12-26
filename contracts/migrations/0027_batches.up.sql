-- Since when new photos have been waiting for enough others to make a paid run worth it. One row for each kind of run.
CREATE TABLE almanac.gathering (
  kind  text PRIMARY KEY,
  since timestamptz NOT NULL DEFAULT now()
);
