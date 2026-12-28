"""Scores written into Immich as tags and stars, against a stand-in for Immich's API."""
import json
from uuid import UUID, uuid4

import pytest

from almanac import store
from almanac.config import Settings
from almanac.publish import scores

OFF, ON, WORDS = Settings(), Settings(write_back=True), Settings(write_words=True)


class Immich:
    def __init__(self, me, ids, stars):
        self.user, self.stars, self.on, self.fail = me, dict(stars), {i: set() for i in ids}, None
        self.words, self.calls = {}, []

    def version(self): return "4.0.0"
    def me(self): return str(self.user)
    def asset(self, a): return {"ownerId": str(self.user), "exifInfo": {"rating": self.stars.get(a), "description": self.words.get(a, "")}}
    def tags(self, names): return {n: n for n in names}

    def tag(self, tags, ids, on=True):
        self.calls += [i for i in ids]
        for i in ids:
            self.on[i] = self.on[i] | set(tags) if on else self.on[i] - set(tags)

    def describe(self, a, text):
        if self.fail == "words":
            raise RuntimeError("cut off")
        self.words[a] = text

    def rate(self, ids, stars):
        if self.fail is True:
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
    scores.queue(conn, ON)
    assert conn.execute("SELECT payload FROM almanac.job WHERE kind='note'").fetchall() == [({"owner": str(me)},)]
    assert scores.write(conn, immich, me, ON) == 3
    assert immich.on[p[0]] == {"Almanac/Quality/7", "Almanac/Emotion/8", "Almanac/Score/8", "Almanac/Moment/3", "Almanac/Print"}
    assert len(immich.calls) == len(set(immich.calls)), "all tags of a photo at once: Immich loses some of them otherwise"
    assert immich.on[p[2]] == {"Almanac/Moment/3"} and not immich.on[p[3]], "a guess is no score, and a photo outside the album gets nothing"
    assert immich.stars == {p[0]: 5, p[1]: 2}
    assert scores.write(conn, immich, me, ON) == 0


def test_lost_tags_are_put_back_and_what_was_just_written_is_not_read_as_a_choice(one):
    conn, immich, me, p = one
    conn.execute("INSERT INTO almanac.last_seen (asset_id, liked, words, print) VALUES (%s,false,'',true)", (p[0],))
    scores.write(conn, immich, me, ON)
    assert conn.execute("SELECT print FROM almanac.last_seen").fetchone() == (False,)
    immich.on[p[0]] = {"Almanac/Score/8", "Almanac/Score/5"}
    conn.execute("UPDATE almanac.written SET done=false, again=1, tags = tags || '{Almanac/Score/5}' WHERE asset_id=%s", (p[0],))
    scores.queue(conn, ON)
    assert scores.write(conn, immich, me, ON) == 1 and immich.stars[p[0]] == 5
    assert immich.on[p[0]] == {"Almanac/Quality/7", "Almanac/Emotion/8", "Almanac/Score/8", "Almanac/Moment/3", "Almanac/Print"}
    assert conn.execute("SELECT again, stars FROM almanac.written WHERE asset_id=%s", (p[0],)).fetchone() == (1, 5)


def test_a_later_choice_follows_and_switching_it_off_takes_everything_away(one):
    conn, immich, me, p = one
    scores.write(conn, immich, me, ON)
    immich.on[p[0]].add("Mine")
    conn.execute("UPDATE almanac.trip_asset SET chosen='album', facts = facts || '{\"quality\": 6}' WHERE asset_id=%s", (p[0],))
    assert scores.write(conn, immich, me, ON) == 1
    assert immich.on[p[0]] == {"Mine", "Almanac/Quality/6", "Almanac/Emotion/8", "Almanac/Score/8", "Almanac/Moment/3"} and immich.stars[p[0]] == 4
    immich.stars[p[0]] = 1  # a person thinks otherwise
    scores.write(conn, immich, me, OFF)
    assert immich.on == {p[0]: {"Mine"}, p[1]: set(), p[2]: set(), p[3]: set()} and immich.stars == {p[0]: 1, p[1]: 2}
    assert not conn.execute("SELECT 1 FROM almanac.written").fetchone()


def test_one_that_was_cut_off_is_finished(one):
    conn, immich, me, p = one
    immich.fail = True
    with pytest.raises(RuntimeError):
        scores.write(conn, immich, me, ON)
    immich.fail = None
    scores.write(conn, immich, me, ON)
    assert immich.stars[p[0]] == 5 and scores.write(conn, immich, me, ON) == 0
    with pytest.raises(PermissionError):
        scores.write(conn, immich, UUID(int=1), ON)


@pytest.fixture
def written(one):
    """The first two photos are of one occasion with a caption, the second has one of its own."""
    conn, immich, me, p = one
    conn.execute("INSERT INTO almanac.moment (id, owner_id, starts_at, ends_at, context, sheet_sha, allowed_sha, upload) VALUES ('m',%s,now(),now(),'{}','s','s','allowed')", (me,))
    for n, a in enumerate(p[:2]):
        conn.execute("INSERT INTO almanac.moment_asset (moment_id, asset_id, position) VALUES ('m',%s,%s)", (a, n))
    conn.execute("INSERT INTO almanac.trip_moment (trip_id, moment_id) VALUES ('t','m')")
    conn.execute("INSERT INTO almanac.answer (moment_id, source, answer) VALUES ('m','person','{\"activity\": [\"air/paragliding\", \"mine/secret\"]}')")
    for cid, kind, photos in (("o", "occasion", p[:2]), ("k", "photo", p[1:2])):
        conn.execute("INSERT INTO almanac.caption (id, trip_id, part_id, kind, position, moments, photos, owners, builds_on, card, people, sheets, names, signs) VALUES (%s,'t','t',%s,0,'{m}',%s,%s,'{}','{}','{\"P1\": \"Kim\"}','{\"m\": \"s\"}',true,true)",
                     (cid, kind, photos, [me]))
    conn.execute("INSERT INTO almanac.caption_text (caption_id, variant, answer) VALUES ('o','x','{\"title\": \"Up high\", \"text\": \"P1 takes off.\"}'), ('k','x','{\"caption\": \"P1 lands.\"}')")
    return one


def test_what_was_done_becomes_a_tag_but_not_a_tag_of_somebodys_own(written):
    conn, immich, me, p = written
    scores.write(conn, immich, me, ON)
    assert "Almanac/Activity/Paragliding" in immich.on[p[0]] & immich.on[p[1]] and not any("ecret" in t for v in immich.on.values() for t in v) and not immich.words


def test_captions_go_into_empty_descriptions_and_can_be_taken_away(written):
    conn, immich, me, p = written
    scores.write(conn, immich, me, WORDS)
    assert immich.words == {p[0]: "Up high\nKim takes off.", p[1]: "Kim lands."} and immich.stars == {p[1]: 2} and not any(immich.on.values()), "an occasion's caption is only on its best photo"
    assert scores.write(conn, immich, me, WORDS) == 0
    conn.execute("UPDATE almanac.caption_text SET answer='{\"caption\": \"Kim is down.\"}' WHERE caption_id='k'")
    immich.words[p[0]] = "My own words"
    assert scores.write(conn, immich, me, WORDS) == 1 and immich.words[p[1]] == "Kim is down."
    scores.write(conn, immich, me, OFF)
    assert immich.words == {p[0]: "My own words", p[1]: ""} and not conn.execute("SELECT 1 FROM almanac.written").fetchone()


def test_a_description_that_is_there_stays_and_one_cut_off_is_finished(written):
    conn, immich, me, p = written
    immich.words[p[0]] = "From the camera"
    immich.fail = "words"
    with pytest.raises(RuntimeError):
        scores.write(conn, immich, me, WORDS)
    immich.fail = None
    scores.write(conn, immich, me, WORDS)
    assert immich.words == {p[0]: "From the camera", p[1]: "Kim lands."} and scores.write(conn, immich, me, WORDS) == 0
    conn.execute("UPDATE almanac.caption_text SET verdict='wrong' WHERE caption_id='k'")
    scores.write(conn, immich, me, WORDS)
    assert immich.words[p[1]] == "", "a caption somebody called wrong is taken away"
