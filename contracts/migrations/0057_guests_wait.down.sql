DROP INDEX almanac.late_photo_guest;
ALTER TABLE almanac.late_photo DROP COLUMN waits, DROP COLUMN guest;
ALTER TABLE almanac.guest_link DROP COLUMN inbox_sealed, DROP COLUMN inbox_link, DROP COLUMN inbox_id;
ALTER TABLE almanac.trip DROP COLUMN guests_add;
