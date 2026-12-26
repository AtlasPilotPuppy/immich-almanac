-- Somebody took back the yes before the photo was sent. It is not laid out again by itself, only if they, or its owner, say yes anew.
ALTER TABLE almanac.photo_score ADD COLUMN stopped_by uuid;
