-- Who pays for what a model does. See almanac.credits.
CREATE TABLE almanac.money (
  user_id    uuid PRIMARY KEY,
  keeper     boolean NOT NULL DEFAULT false,   -- set up this page
  immich     boolean NOT NULL DEFAULT false,   -- an admin of Immich, or the keeper: always a manager
  manages    boolean NOT NULL DEFAULT false,   -- made a manager by one of those
  mails      boolean NOT NULL DEFAULT true,    -- wants mails about requests, answers and the budget
  monthly    numeric(8,2) NOT NULL DEFAULT 0 CHECK (monthly >= 0),
  monthly_at timestamptz NOT NULL DEFAULT now() -- the first month that brings something is the one after this
);
CREATE TABLE almanac.request (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id     uuid NOT NULL,
  key         text NOT NULL,                   -- what it is about: run:7, write:<trip>, score:<trip>, credits
  usd         numeric(10,2) NOT NULL CHECK (usd > 0),
  body        jsonb NOT NULL DEFAULT '{}',     -- what is done after a yes
  note        text,
  state       text NOT NULL DEFAULT 'open' CHECK (state IN ('open','approved','declined','expired','withdrawn')),
  answered_by uuid,
  answer      text,
  problem     text,                            -- approved, but it could not begin
  asked_at    timestamptz NOT NULL DEFAULT now(),
  answered_at timestamptz,
  mailed_at   timestamptz                      -- managers were told
);
CREATE UNIQUE INDEX request_open_once ON almanac.request (user_id, key) WHERE state = 'open';
CREATE TABLE almanac.credit (
  id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id uuid NOT NULL,
  usd     numeric(10,2) NOT NULL,              -- below zero: taken back
  why     text NOT NULL CHECK (why IN ('given','monthly','approved')),
  by      uuid,
  note    text,
  month   date CHECK ((month IS NOT NULL) = (why = 'monthly')),
  request bigint REFERENCES almanac.request(id),
  at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX credit_user_idx ON almanac.credit (user_id);
CREATE UNIQUE INDEX credit_once_a_month ON almanac.credit (user_id, month) WHERE why = 'monthly';
CREATE TABLE almanac.notice (key text PRIMARY KEY, at timestamptz NOT NULL DEFAULT now()); -- mails that are sent once

ALTER TABLE almanac.job ADD COLUMN payer uuid;         -- for what belongs to no run
ALTER TABLE almanac.model_call ADD COLUMN payer uuid;  -- NULL: by itself, or from before there were credits
ALTER TABLE almanac.model_call ADD COLUMN uncounted boolean NOT NULL DEFAULT false; -- a manager's: known, but no credits are used
CREATE INDEX model_call_payer_idx ON almanac.model_call (payer) INCLUDE (cost_usd, uncounted) WHERE payer IS NOT NULL;

-- One run is sent at a time. Others wait: for their turn (line), for a manager's yes (asked), or for somebody to look at sheets (look).
ALTER TABLE almanac.work ADD COLUMN payer uuid;
ALTER TABLE almanac.work ADD COLUMN only_of uuid;      -- only trips this person was on
ALTER TABLE almanac.work ADD COLUMN lined_at timestamptz;
ALTER TABLE almanac.work ADD COLUMN front timestamptz; -- a manager moved it to the front
ALTER TABLE almanac.work DROP CONSTRAINT work_state_check;
ALTER TABLE almanac.work ADD CONSTRAINT work_state_check CHECK (state IN ('sorting','ready','asked','line','sending','look','paused','done','stopped'));
DROP INDEX almanac.work_one_at_a_time;
CREATE UNIQUE INDEX work_one_is_sent ON almanac.work ((true)) WHERE state = 'sending';
