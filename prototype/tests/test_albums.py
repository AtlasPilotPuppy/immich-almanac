"""An album in Immich, made and then brought up to date, against a stand-in for Immich's API."""
import json
from uuid import uuid4

import pytest

from almanac import store
from almanac.publish import albums


class Immich:
    def __init__(self, me):
        self.user, self.all, self.fail = str(me), {}, None

    def version(self): return "4.0.0"
    def me(self): return self.user
    def my_albums(self): return [{"id": i, "albumName": a["title"]} for i, a in self.all.items()]
    def reactions(self, album): return [0, 0]
    def album_assets(self, album): return set(self.all[album]["ids"])
    def delete_album(self, album): del self.all[album]

    def create_album(self, title, text, others):
        self.all[i := str(uuid4())] = {"title": title, "text": text, "ids": [], "users": others}
        return i

    def album(self, album):
        a = self.all[album]
        return {"albumName": a["title"], "description": a["text"], "albumThumbnailAssetId": a["ids"][0] if a["ids"] else None, "albumUsers": [{"user": {"id": u}, "role": "editor"} for u in [self.user, *a["users"]]]}

    def add_assets(self, album, ids):
        for n, i in enumerate(ids):
            if self.fail == n:
                raise RuntimeError("cut off")
            self.all[album]["ids"] += [i] if i not in self.all[album]["ids"] else []
        return {}

    def remove_assets(self, album, ids): self.all[album]["ids"] = [i for i in self.all[album]["ids"] if i not in ids]

    def update_album(self, album, title=None, description=None):
        self.all[album] |= {k: v for k, v in (("title", title), ("text", description)) if v is not None}


@pytest.fixture
def one(conn):
    store.migrate(conn)
    me, other, photos = uuid4(), uuid4(), sorted(str(uuid4()) for _ in range(6))
    for t, kind, parent, title in (("whole", "journey", None, "The journey"), ("part", "chapter", "whole", "The first part")):
        conn.execute("INSERT INTO almanac.trip (id, members, source, first_day, last_day, facts, kind, parent, title, description, status, approved_by, typed) VALUES (%s,%s,'partners','2026-01-01','2026-01-05',%s,%s,%s,%s,'Text.','approved',%s,true)",
                     (t, [me, other], json.dumps({}), kind, parent, title, me))
        for n, a in enumerate(photos):
            conn.execute("INSERT INTO almanac.trip_asset (trip_id, asset_id, position, chosen, value, short) VALUES (%s,%s,%s,'album',7,%s)", (t, a, n, n < 4))
        conn.execute("UPDATE almanac.trip SET cover=%s::uuid[] WHERE id=%s", ([photos[2]], t))
    return conn, Immich(me), photos


def choose(conn, photo, on):
    conn.execute("UPDATE almanac.trip_asset SET chosen=%s, short=true WHERE trip_id='whole' AND asset_id=%s", ("album" if on else None, photo))


def test_an_album_has_the_short_choice_its_best_photo_in_front_and_a_part_says_where_it_belongs(one):
    conn, immich, photos = one
    a, b = (immich.all[albums.make(conn, immich, t)] for t in ("whole", "part"))
    assert set(a["ids"]) == set(photos[:4]) and a["ids"][0] == photos[2] and len(a["users"]) == 1
    assert a["text"] == "Text." and b["text"] == "Text.\n\nPart of “The journey”."
    assert not albums.behind(conn, "whole") and not albums.behind(conn, "part")


def test_what_is_chosen_later_goes_to_the_same_album_and_what_people_did_there_stays(one):
    conn, immich, photos = one
    i = albums.make(conn, immich, "whole")
    guest = str(uuid4())
    immich.all[i]["ids"].append(guest)          # somebody added one of theirs
    immich.all[i]["ids"].remove(photos[0])      # and took one out
    immich.all[i]["text"] = "Our own words."
    choose(conn, photos[1], False), choose(conn, photos[5], True)
    conn.execute("UPDATE almanac.trip SET title='A better name', description='New text.' WHERE id='whole'")
    assert albums.behind(conn, "whole") and albums.update(conn, immich, "whole")
    a = immich.all[i]
    assert set(a["ids"]) == {photos[2], photos[3], photos[5], guest} and (a["title"], a["text"]) == ("A better name", "Our own words.")
    assert not albums.behind(conn, "whole") and len(immich.all) == 1
    choose(conn, photos[1], True)
    albums.update(conn, immich, "whole")
    assert photos[1] in immich.all[i]["ids"] and photos[0] not in immich.all[i]["ids"]
    with pytest.raises(albums.Changed):
        albums.take_back(conn, immich, "whole")


def test_an_update_that_was_cut_off_is_finished_and_the_album_can_still_be_taken_back(one):
    conn, immich, photos = one
    i = albums.make(conn, immich, "whole")
    choose(conn, photos[4], True), choose(conn, photos[5], True), choose(conn, photos[1], False)
    immich.fail = 1
    with pytest.raises(RuntimeError):
        albums.update(conn, immich, "whole")
    immich.fail = None
    assert albums.behind(conn, "whole") and albums.update(conn, immich, "whole")
    assert set(immich.all[i]["ids"]) == {photos[n] for n in (0, 2, 3, 4, 5)}
    choose(conn, photos[4], False)
    albums.update(conn, immich, "whole")
    assert photos[4] not in immich.all[i]["ids"], "a photo added before the cut is ours to take out again"
    assert albums.take_back(conn, immich, "whole") and not immich.all


def test_only_its_owner_changes_an_album(one):
    conn, immich, _ = one
    albums.make(conn, immich, "whole")
    with pytest.raises(PermissionError):
        albums.update(conn, Immich(uuid4()), "whole")
