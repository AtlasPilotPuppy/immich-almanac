-- A link outlives the journey it was made for, which may be cut anew. It then counts only for a journey of the same people.
ALTER TABLE almanac.trip_album ADD COLUMN members uuid[];
UPDATE almanac.trip_album a SET members = t.members FROM almanac.trip t WHERE t.id = a.trip_id;
