-- What a day was, in the words of somebody who was there. It stands above the calendar and above what a model saw.
CREATE TABLE almanac.day_name (
  said_by uuid NOT NULL,
  day     date NOT NULL,
  name    text NOT NULL,
  at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (said_by, day)
);
