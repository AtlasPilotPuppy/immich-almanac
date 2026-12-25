-- Almanac's own schema. No foreign keys into public: Immich restore drops that schema.
-- The schema itself is created by the migrator (or deploy/roles.sql), not here.

CREATE TABLE almanac.user_setting (
  owner_id      uuid PRIMARY KEY,
  cloud_consent boolean,              -- NULL: follow the instance default
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE almanac.job (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind        text NOT NULL,
  key         text NOT NULL,          -- idempotency key within a kind
  payload     jsonb NOT NULL DEFAULT '{}',
  state       text NOT NULL DEFAULT 'queued'
              CHECK (state IN ('queued','running','done','dead')),
  priority    int NOT NULL DEFAULT 0, -- higher first
  attempts    int NOT NULL DEFAULT 0,
  max_attempts int NOT NULL DEFAULT 5,
  run_after   timestamptz NOT NULL DEFAULT now(),
  lease_token uuid,
  lease_until timestamptz,
  last_error  text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (kind, key)
);
CREATE INDEX job_claim_idx ON almanac.job (kind, priority DESC, id) WHERE state IN ('queued','running');

CREATE TABLE almanac.run (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  stage      text NOT NULL,
  dry_run    boolean NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE almanac.change (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id     uuid NOT NULL REFERENCES almanac.run(id),
  owner_id   uuid NOT NULL,
  op         text NOT NULL,
  target     jsonb NOT NULL,
  before     jsonb,
  after      jsonb,
  status     text NOT NULL DEFAULT 'planned'
             CHECK (status IN ('planned','applied','undone','failed')),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX change_run_idx ON almanac.change (run_id, id);

CREATE TABLE almanac.model_call (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  cache_key     text NOT NULL,
  tier          text NOT NULL,
  model         text NOT NULL,
  owner_ids     uuid[] NOT NULL,
  status        text NOT NULL CHECK (status IN ('reserved','ok','failed','unknown')),
  cost_usd      numeric(12,6) NOT NULL,
  input_tokens  int,
  output_tokens int,
  response      jsonb,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX model_call_cache_idx ON almanac.model_call (cache_key) WHERE status = 'ok';
