-- Immich refused to close a guest's link for uploads, so it was deleted and another one made: they need that one. Null: not so, or it was sent since. See almanac.guests.
ALTER TABLE almanac.guest_link ADD COLUMN replaced_at timestamptz;
