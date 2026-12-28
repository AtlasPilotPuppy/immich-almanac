-- What guests send waits in an album of its own in Immich until somebody on the trip takes it into the album. See almanac.guests, almanac.late.
ALTER TABLE almanac.trip ADD COLUMN guests_add text CHECK (guests_add IN ('no','look','straight')); -- may guests add photos to its album: not at all, after a look, at once; null: after a look
ALTER TABLE almanac.guest_link ADD COLUMN inbox_id uuid;      -- the album in Immich where their photos wait; null: none was needed yet
ALTER TABLE almanac.guest_link ADD COLUMN inbox_link uuid;    -- the link that lets them add to it
ALTER TABLE almanac.guest_link ADD COLUMN inbox_sealed bytea; -- its address, encrypted
ALTER TABLE almanac.late_photo ADD COLUMN guest uuid;         -- the guest_link it came through; null: not known, or no guest's
ALTER TABLE almanac.late_photo ADD COLUMN waits boolean NOT NULL DEFAULT false; -- nobody has said yet whether it goes into the album
CREATE INDEX late_photo_guest ON almanac.late_photo (guest) WHERE guest IS NOT NULL;
-- Links that let guests add at once keep doing so.
UPDATE almanac.trip SET guests_add='straight' WHERE id IN (SELECT trip_id FROM almanac.guest_link WHERE upload AND state <> 'ended');
