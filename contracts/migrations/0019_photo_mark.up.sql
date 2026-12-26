-- What a person says about one photo: its kind, the questions of contracts/quality.toml, and top: this frame stands for the picture.
CREATE TABLE almanac.photo_mark (
    asset_id uuid PRIMARY KEY,
    said     jsonb NOT NULL,
    said_by  uuid NOT NULL,
    said_at  timestamptz NOT NULL DEFAULT now()
);
