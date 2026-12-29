-- Asked for again while it is being done: the job is done once more after that, as it may have read what counts before it was changed. See almanac.jobs.
ALTER TABLE almanac.job ADD COLUMN rerun boolean NOT NULL DEFAULT false;
