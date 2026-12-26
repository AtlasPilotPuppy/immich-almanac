-- How many key pictures a person wants for this trip. Null: worked out from how special it is, see almanac.compose.
ALTER TABLE almanac.trip ADD COLUMN keys integer CHECK (keys BETWEEN 0 AND 60);
