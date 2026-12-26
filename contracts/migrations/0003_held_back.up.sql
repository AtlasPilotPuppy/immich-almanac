-- Photos the local privacy filter holds back, why, and what a person decided about them.
ALTER TABLE almanac.moment_asset ADD COLUMN why text, ADD COLUMN score real;  -- score: 0 probably a mistake, 1 surely private

CREATE TABLE almanac.reviewed_asset (
  asset_id uuid PRIMARY KEY,
  owner_id uuid NOT NULL,
  fine     boolean NOT NULL     -- true: treat like any other photo; false: never send it, never put it in an album
);

-- The photos drawn in a trip's preview and the hash of that file, so it is shown only to people who may see them all.
ALTER TABLE almanac.trip ADD COLUMN cover uuid[], ADD COLUMN cover_sha text;
