-- Names people give here. A key that may do so writes them into Immich; until then, or without one, they count here only.
CREATE TABLE almanac.person_name (
  owner_id uuid NOT NULL,
  person   uuid NOT NULL,             -- Immich's person, of this owner
  name     text NOT NULL,
  state    text NOT NULL DEFAULT 'here' CHECK (state IN ('here','asked','made')),
  at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, person)
);
-- One person, however each library calls them: worked out from the faces, on this server.
CREATE TABLE almanac.face_name (
  owner_id uuid NOT NULL,
  person   uuid NOT NULL,
  who      uuid NOT NULL,             -- the account of that person, else one of the persons that are the same
  name     text NOT NULL,
  PRIMARY KEY (owner_id, person)
);
CREATE TABLE almanac.not_same (a uuid NOT NULL, b uuid NOT NULL, said_by uuid NOT NULL, at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (a, b), CHECK (a < b));
-- 'here': counts because they were on the trip together, without an album in Immich.
ALTER TABLE almanac.lent DROP CONSTRAINT lent_state_check;
ALTER TABLE almanac.lent ADD CONSTRAINT lent_state_check CHECK (state IN ('asked','made','back','here'));
