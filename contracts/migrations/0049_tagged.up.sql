-- Who is on a photo, said by hand: where Immich found no face, or a face in too few photos to tell somebody apart. Stays in Almanac.
CREATE TABLE almanac.somebody (            -- people Immich does not know. For all others Immich's own person is used
  owner_id uuid NOT NULL,                  -- whose people they count to: whoever named them first
  person   uuid NOT NULL DEFAULT gen_random_uuid(),
  name     text NOT NULL,
  at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, person)
);
CREATE TABLE almanac.photo_person (
  asset_id uuid NOT NULL,
  owner_id uuid NOT NULL,
  person   uuid NOT NULL,                  -- of Immich, or of almanac.somebody
  face     uuid,                           -- which of the faces Immich found there. NULL: on the photo, but no face of theirs was found
  said_by  uuid NOT NULL,
  at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (asset_id, owner_id, person)
);
CREATE INDEX photo_person_person ON almanac.photo_person (owner_id, person);
