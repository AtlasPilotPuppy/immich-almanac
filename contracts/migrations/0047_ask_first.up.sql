-- Whose yes a join is still waiting for: the owners of the faces who did not make it and want to be asked. Empty: it counts.
ALTER TABLE almanac.same_face ADD COLUMN waiting uuid[] NOT NULL DEFAULT '{}';
