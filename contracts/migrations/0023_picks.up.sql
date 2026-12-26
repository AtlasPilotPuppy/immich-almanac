-- What of a trip goes into its album, and what is worth a print. chosen: null (stays in Immich only), 'album' or 'print' (which is in the album too).
-- value: the album score; null: not judged, and then it goes in. why: reasons, see contracts/worth.toml. Made anew with every update, a person's own choice (photo_mark) comes first.
ALTER TABLE almanac.trip_asset ADD COLUMN chosen text CHECK (chosen IN ('album','print')), ADD COLUMN value real, ADD COLUMN why text[];
