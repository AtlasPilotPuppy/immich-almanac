"""Scores written into Immich as tags and stars, against a stand-in for Immich's API."""
import json
from uuid import UUID, uuid4

import pytest

from almanac import store
from almanac.publish import scores


class Immich:
    def __init__(self, me, ids, stars):
        self.user, self.stars, self.on, self.fail = me, dict(stars), {i: set() for i in ids}, None

    def version(self): return "4.0.0"
    def me(self): return str(self.user)
    def asset(self, a): return {"ownerId": str(self.user), "exifInfo": {"rating": self.stars.get(a)}}
    def tags(self, names): return {n: n for n in names}

    def tag(self, tag, ids, on=True):
        for i in ids:
            self.on[i].add(tag) if on else self.on[i].discard(tag)

    def rate(self, ids, stars):
        if self.fail:
            raise RuntimeError("cut off")
        self.stars |= dict.fromkeys(ids, stars)


@pytest.fixture
def one(conn):
    store.migrate(conn)
    me, photos = uuid4(), sorted(str(uuid4()) for _ in range(4))
    conn.execute("INSERT INTO almanac.trip (id, members, source, first_day, last_day, facts, kind, title, status) VALUES ('t',%s,'own','2026-01-01','2026-01-05','{}','trip','T','published')", ([me],))
    for n, (a, by) in enumerate(zip(photos, ("models", "you", "server", "models"))):
        conn.execute("INSERT INTO almanac.trip_asset (trip_id, asset_id, position, chosen, value, facts) VALUES ('t',%s,%s,%s,%s,%s)",
                     (a, n, "print" if n == 0 else "album", 8 - n, json.dumps({"by": by, "quality": 7 - n, "feeling": 8, "weight": 2.9 if n < 3 else 0, "owner": str(me)})))
    run = conn.execute("INSERT INTO almanac.run (stage, dry_run) VALUES ('albums',false) RETURNING id").fetchone()[0]
    conn.execute("INSERT INTO almanac.change (run_id, owner_id, op, target, status) VALUES (%s,%s,'create_album',%s,'applied')", (run, me, json.dumps({"trip": "t", "asset_ids": photos[:3], "not_added": {}})))
    return conn, Immich(me, photos, {photos[1]: 2}), me, photos


def test_album_photos_get_their_scores_and_a_persons_stars_stay(one):
    conn, immich, me, p = one
    scores.queue(conn, True)
    assert conn.execute("SELECT payload FROM almanac.job WHERE kind='note'").fetchall() == [({"owner": str(me)},)]
    assert scores.write(conn, immich, me, True) == 3
    assert immich.on[p[0]] == {"Almanac/Quality/7", "Almanac/Emotion/8", "Almanac/Score/8", "Almanac/Moment/3", "Almanac/Print"}
    assert immich.on[p[2]] == {"Almanac/Moment/3"} and not immich.on[p[3]], "a guess is no score, and a photo outside the album gets nothing"
    assert immich.stars == {p[0]: 5, p[1]: 2}
    assert scores.write(conn, immich, me, True) == 0


def test_a_later_choice_follows_and_switching_it_off_takes_everything_away(one):
    conn, immich, me, p = one
    scores.write(conn, immich, me, True)
    immich.on[p[0]].add("Mine")
    conn.execute("UPDATE almanac.trip_asset SET chosen='album', facts = facts || '{\"quality\": 6}' WHERE asset_id=%s", (p[0],))
    assert scores.write(conn, immich, me, True) == 1
    assert immich.on[p[0]] == {"Mine", "Almanac/Quality/6", "Almanac/Emotion/8", "Almanac/Score/8", "Almanac/Moment/3"} and immich.stars[p[0]] == 4
    immich.stars[p[0]] = 1  # a person thinks otherwise
    scores.write(conn, immich, me, False)
    assert immich.on == {p[0]: {"Mine"}, p[1]: set(), p[2]: set(), p[3]: set()} and immich.stars == {p[0]: 1, p[1]: 2}
    assert not conn.execute("SELECT 1 FROM almanac.written").fetchone()


def test_one_that_was_cut_off_is_finished(one):
    conn, immich, me, p = one
    immich.fail = True
    with pytest.raises(RuntimeError):
        scores.write(conn, immich, me, True)
    immich.fail = None
    scores.write(conn, immich, me, True)
    assert immich.stars[p[0]] == 5 and scores.write(conn, immich, me, True) == 0
    with pytest.raises(PermissionError):
        scores.write(conn, immich, UUID(int=1), True)
