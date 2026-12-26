-- Who may use the page besides the first person, and who has signed in. One kind of access: everybody here may do the same.
CREATE TABLE almanac.access (
  user_id    uuid PRIMARY KEY,
  allowed_by uuid NOT NULL,
  allowed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE almanac.session (
  token_sha bytea PRIMARY KEY,            -- only the browser knows the token itself
  user_id   uuid NOT NULL,
  made_at   timestamptz NOT NULL DEFAULT now(),
  seen_at   timestamptz NOT NULL DEFAULT now()
);
-- The person who looked at a contact sheet and said yes. NULL: a run let it go without a look.
ALTER TABLE almanac.moment ADD COLUMN looked_by uuid;
-- Only where it is certain that a person looked: the owner's name was also written when nobody had. The others are looked at once more.
UPDATE almanac.moment SET looked_by = allowed_by WHERE upload = 'allowed' AND allowed_by <> owner_id;
