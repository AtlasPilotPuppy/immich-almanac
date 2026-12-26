-- Who gave the go-ahead for a set, and when it was last checked that they may still see and send it.
ALTER TABLE almanac.moment ADD COLUMN allowed_by uuid, ADD COLUMN checked_at timestamptz;
