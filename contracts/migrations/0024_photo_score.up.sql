-- One word per person and photo: a partner's correction must not replace what the owner said.
ALTER TABLE almanac.photo_mark DROP CONSTRAINT photo_mark_pkey, ADD PRIMARY KEY (asset_id, said_by);
-- What the critics think of a trip photo, one row a photo, asked for once. Without a draft it waits to be sent.
-- user_id: who said yes, to these providers (allowed_to) and to this much (allowed_what). standing: by their setting for new photos,
-- which must still hold when it is sent; otherwise by a yes for this very photo.
-- ask: what was measured, with the kind. names: first names recognised. versions: RAW and JPEG of the shot. sha: the small copy.
-- used: whether albums and prints were chosen with it.
CREATE TABLE almanac.photo_score (
    asset_id     uuid PRIMARY KEY,
    owner_id     uuid NOT NULL,
    user_id      uuid NOT NULL,
    standing     boolean NOT NULL,
    allowed_to   text[] NOT NULL,
    allowed_what text NOT NULL,
    allowed_at   timestamptz NOT NULL DEFAULT now(),
    ask          jsonb NOT NULL,
    names        text[] NOT NULL,
    versions     uuid[] NOT NULL,
    sha          text NOT NULL,
    checked_at   timestamptz NOT NULL DEFAULT now(),
    draft        jsonb,
    drafted_by   text,
    scored_at    timestamptz,
    used         boolean NOT NULL DEFAULT false
);
-- How a person's library looked when their trips were last built, so that `watch` builds only what changed.
CREATE TABLE almanac.watched (
    user_id uuid PRIMARY KEY,
    state   text NOT NULL,
    at      timestamptz NOT NULL DEFAULT now()
);
