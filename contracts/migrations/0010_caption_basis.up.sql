-- What a caption rests on besides its pictures, and what a go-ahead covered.
ALTER TABLE almanac.caption ADD COLUMN level text;        -- how much about places its card tells; a stricter setting since then stops it
ALTER TABLE almanac.moment ADD COLUMN allowed_to text[];  -- the providers named on the page when the go-ahead was given
-- Photos held back for good because a model saw medical care in them. A person can still say they are fine.
CREATE TABLE almanac.held_asset (
  asset_id uuid PRIMARY KEY,
  owner_id uuid NOT NULL,
  why      text NOT NULL
);
