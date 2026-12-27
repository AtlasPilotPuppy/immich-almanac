-- Two faces that somebody said are one person, whatever they are called and however little alike they look. Their opposite is not_same.
CREATE TABLE almanac.same_face (
  a_owner uuid NOT NULL, a uuid NOT NULL,    -- a face is a person of Immich in somebody's library
  b_owner uuid NOT NULL, b uuid NOT NULL,
  said_by uuid NOT NULL,
  at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (a_owner, a, b_owner, b),
  CHECK ((a_owner, a) < (b_owner, b))
);
