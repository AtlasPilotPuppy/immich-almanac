-- What a person's photos say about their places, people, food and customs, and what links them. Of one person only; built when they
-- ask for it. key: what stays the same when a name is corrected. stamp: of the facts an occasion's links were made from, so that a
-- run writes only what is new or changed. An occasion that is gone takes its links with it.
CREATE TABLE almanac.node (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id uuid NOT NULL,
    kind     text NOT NULL CHECK (kind IN ('person','town','country','dish','custom','festival','activity')),
    key      text NOT NULL,
    name     text NOT NULL,
    about    text,
    part_of  bigint REFERENCES almanac.node(id) ON DELETE SET NULL,
    UNIQUE (owner_id, kind, key)
);
CREATE TABLE almanac.graph_moment (
    moment_id text PRIMARY KEY REFERENCES almanac.moment(id) ON DELETE CASCADE,
    stamp     text NOT NULL,
    made_at   timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE almanac.edge (
    moment_id text NOT NULL REFERENCES almanac.graph_moment(moment_id) ON DELETE CASCADE,
    node_id   bigint NOT NULL REFERENCES almanac.node(id) ON DELETE CASCADE,
    sure      boolean NOT NULL,
    photos    integer,
    PRIMARY KEY (moment_id, node_id)
);
CREATE INDEX ON almanac.edge (node_id);
