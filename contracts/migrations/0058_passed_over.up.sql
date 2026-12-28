-- Photos of trips that a run does not send although nobody scored them: the overview and every price leave them out, as the run itself does. See almanac.quality.score.settle.
CREATE TABLE almanac.passed_over (
    asset_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    why      text NOT NULL CHECK (why IN ('alike','people')) -- looks like one that goes for it; a person rated it, or said no
);
CREATE INDEX passed_over_owner ON almanac.passed_over (owner_id);
ALTER TABLE almanac.watched ADD COLUMN passed text; -- what it was worked out from; null: not yet
