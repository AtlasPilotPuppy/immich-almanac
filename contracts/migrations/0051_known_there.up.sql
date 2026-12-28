-- Whom somebody named by hand becomes a person in Immich too, so that Immich recognises them on other photos by itself.
CREATE TABLE almanac.known_there (         -- which person of Immich this is, in each library where one was needed
  owner_id uuid NOT NULL,
  person   uuid NOT NULL,                  -- as in photo_person
  library  uuid NOT NULL,
  immich   uuid NOT NULL,
  name     text,                           -- as it was written there last; NULL: the person was there before and has their own name
  rename_to text,                          -- another name to write there, set only while the library's owner lets others name people and has not renamed them
  own      boolean NOT NULL DEFAULT true,  -- whether the library's owner said so too. Else the name is shown, but opens no album and puts nobody on a trip
  at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (owner_id, person, library)
);
CREATE TABLE almanac.face_given (          -- faces given to a person in Immich, or waiting for it
  face     uuid PRIMARY KEY,
  asset_id uuid NOT NULL,
  library  uuid NOT NULL,                  -- whose photo it is: written with their key
  owner_id uuid NOT NULL,
  person   uuid NOT NULL,
  immich   uuid,                           -- whom it was given to last
  state    text NOT NULL DEFAULT 'asked' CHECK (state IN ('asked', 'made')),
  at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX face_given_library ON almanac.face_given (library) WHERE state = 'asked';
-- Names given while the Immich keys were being replaced were tried five times and then dropped. Such a job waits from now on; these are tried again.
UPDATE almanac.job SET state='queued', attempts=0, run_after=now(), last_error=NULL WHERE kind='name' AND state='dead' AND last_error LIKE 'HTTP 401 %';
