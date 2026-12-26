-- Whose words an album has: a partner who may see a trip they were not on does not see what its owner typed.
ALTER TABLE almanac.trip ADD COLUMN typed_by uuid;
