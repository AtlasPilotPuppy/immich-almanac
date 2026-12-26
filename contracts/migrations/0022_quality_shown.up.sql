-- What the page had filled in when a person answered, without what was added for that person's own taste. Only a change of what was
-- shown says something about the person; that a draft was rounded, or already moved, does not.
ALTER TABLE almanac.quality_task ADD COLUMN shown jsonb;
-- What the page said would be sent when somebody gave their go-ahead. A go-ahead never covers more than that.
ALTER TABLE almanac.quality_task ADD COLUMN allowed_what text;
