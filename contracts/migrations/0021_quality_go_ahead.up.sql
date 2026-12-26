-- A person's go-ahead to send a photo laid out for judging to the critics. It is apart from the go-ahead for a contact sheet, which
-- covers other pictures. allowed_to: the providers the page named.
ALTER TABLE almanac.quality_task ADD COLUMN allowed_by uuid, ADD COLUMN allowed_to text[], ADD COLUMN allowed_at timestamptz;
