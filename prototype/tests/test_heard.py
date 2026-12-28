"""What people change in Immich: the owner's word counts at once, others only suggest, and all of it can be put back."""
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from psycopg.types.json import Jsonb

from almanac import heard
from almanac.publish import albums, scores
from almanac.web import Site
from test_pipeline import world  # noqa: F401


@pytest.fixture
def made(world):  # noqa: F811
    """A trip with its album in Immich. Returns (its page, trip, photos in the album, album)."""
    world.pipe.build(world.group(), 0)
    c, album, site = world.conn, uuid4(), Site(world.pipe, world.a)
    trip = next(t["id"] for t in site.trips() if t["source"] == "partners")
    c.execute("UPDATE almanac.trip_asset SET chosen='album', short=true, value=6 WHERE trip_id=%s", (trip,))
    c.execute("UPDATE almanac.trip SET status='published', title='The lake', description='Four days.', typed=true, typed_by=%s, approved_by=%s WHERE id=%s", (world.a, world.a, trip))
    photos = [a for a, in c.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s ORDER BY position", (trip,))]
    c.execute("INSERT INTO public.album (id, \"albumName\", description) VALUES (%s,'The lake','Four days.')", (album,))
    c.execute("INSERT INTO public.album_user (\"albumId\", \"userId\", role) VALUES (%s,%s,'owner')", (album, world.a))
    for a in photos:
        c.execute('INSERT INTO public.album_asset ("albumId", "assetId") VALUES (%s,%s)', (album, a))
    run = c.execute("INSERT INTO almanac.run (stage, dry_run) VALUES ('albums',false) RETURNING id").fetchone()[0]
    c.execute("INSERT INTO almanac.change (run_id, owner_id, op, target, after, status) VALUES (%s,%s,'create_album',%s,%s,'applied')", (run, world.a, Jsonb({"trip": trip, "album_id": str(album), "asset_ids": list(map(str, photos)), "not_added": {},
              "made": {"title": "The lake", "description": "Four days."}}), Jsonb({"title": "The lake", "description": "Four days."})))
    heard.look(world.pipe)
    assert not c.execute("SELECT 1 FROM almanac.heard").fetchone(), "nobody did anything yet"
    return site, trip, photos, album


def chosen(world, trip, photo):  # noqa: F811
    return world.conn.execute("SELECT chosen FROM almanac.trip_asset WHERE trip_id=%s AND asset_id=%s", (trip, photo)).fetchone()[0]


def test_what_the_owner_takes_out_stays_out_and_can_come_back(world, made):  # noqa: F811
    site, trip, photos, album = made
    c, a = world.conn, next(p for p in photos if world.pipe.db.owners_of([p]) == {world.a})
    c.execute('DELETE FROM public.album_asset WHERE "assetId"=%s', (a,))
    assert heard.look(world.pipe) == 1 and heard.look(world.pipe) == 0
    assert chosen(world, trip, a) is None and not albums.behind(c, trip), "the album is so already"
    said = site.post("heard", {})
    assert [(x["what"], x["now"], x["you"], x["itself"]) for x in said["done"]] == [("album", False, True, True)] and not said["open"]
    site.post("heard", {"id": said["done"][0]["id"], "do": "undo"})
    assert chosen(world, trip, a) == "album" and albums.behind(c, trip) and heard.look(world.pipe) == 0, "it is not learned again"
    c.execute('INSERT INTO public.album_asset ("albumId", "assetId") VALUES (%s,%s)', (album, a))  # as an update of the album does
    c.execute("UPDATE almanac.change SET target = jsonb_set(target, '{asset_ids}', (target->'asset_ids') || to_jsonb(%s::text))", (str(a),))
    assert heard.look(world.pipe) == 0
    c.execute('DELETE FROM public.album_asset WHERE "assetId"=%s', (a,))
    assert heard.look(world.pipe) == 1 and chosen(world, trip, a) is None, "taken out once more"
    c.execute('INSERT INTO public.album_asset ("albumId", "assetId") VALUES (%s,%s)', (album, a))
    assert heard.look(world.pipe) == 1 and chosen(world, trip, a) == "album", "and put back"
    i = site.post("heard", {})["done"][0]["id"]
    site.post("heard", {"id": i, "do": "undo"})
    with pytest.raises(ValueError):
        site.post("heard", {"id": i, "do": "undo"})


def test_others_suggest_unless_their_word_counts_too(world, made):  # noqa: F811
    site, trip, photos, album = made
    c = world.conn
    c.execute("INSERT INTO public.album_user (\"albumId\", \"userId\", role) VALUES (%s,%s,'editor')", (album, world.b))
    c.execute('DELETE FROM public.album_asset WHERE "assetId" = ANY(%s)', (photos[:2],))
    assert heard.look(world.pipe) == 2 and chosen(world, trip, photos[0]) == "album"
    assert site.state()["suggested"] == 2 and site.post("heard", {})["open"][0]["by"] is None, "Immich does not tell who it was"
    c.execute('INSERT INTO public.album_asset ("albumId", "assetId") VALUES (%s,%s)', (album, photos[1]))  # they thought better of it
    heard.look(world.pipe)
    one, = Site(world.pipe, world.b).post("heard", {})["open"]
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("heard", {"id": one["id"], "do": "take"})
    assert not Site(world.pipe, world.stranger).post("heard", {})["open"]
    Site(world.pipe, world.b).post("heard", {"id": one["id"], "do": "take"})
    assert chosen(world, trip, photos[0]) is None and site.post("heard", {})["done"][0]["state"] == "taken"
    world.pipe.settings = replace(world.pipe.settings, take_changes=True)
    c.execute('DELETE FROM public.album_asset WHERE "assetId"=%s', (photos[2],))
    heard.look(world.pipe)
    assert chosen(world, trip, photos[2]) is None


def test_a_deleted_photo_or_an_emptied_album_says_nothing(world, made):  # noqa: F811
    site, trip, photos, album = made
    c = world.conn
    c.execute('UPDATE public.asset SET "deletedAt"=now() WHERE id=%s', (photos[0],))
    c.execute('DELETE FROM public.album_asset WHERE "assetId"=%s', (photos[0],))
    assert heard.look(world.pipe) == 0
    c.execute("DELETE FROM public.album_asset")
    assert heard.look(world.pipe) == 0
    c.execute("DELETE FROM public.album")
    assert heard.look(world.pipe) == 0


def test_stars_and_favourites_count_from_when_they_change(world, made):  # noqa: F811
    site, trip, photos, album = made
    c = world.conn
    a, b = [p for p in photos if world.pipe.db.owners_of([p]) == {world.a}][:2]
    c.execute('UPDATE public.asset_exif SET rating=5 WHERE "assetId"=%s', (a,))
    c.execute("UPDATE almanac.trip_asset SET chosen=NULL WHERE asset_id=%s", (b,))
    c.execute("DELETE FROM public.album_asset WHERE \"assetId\"=%s", (b,))
    c.execute("UPDATE almanac.change SET target = jsonb_set(target, '{asset_ids}', (target->'asset_ids') - %s::text)", (str(b),))
    c.execute('UPDATE public.asset SET "isFavorite"=true WHERE id=%s', (b,))
    assert heard.look(world.pipe) == 2 and heard.look(world.pipe) == 0
    assert c.execute("SELECT said->>'score' FROM almanac.photo_mark WHERE asset_id=%s", (a,)).fetchone() == ("9",) and chosen(world, trip, b) == "album"
    c.execute("INSERT INTO almanac.written (asset_id, owner_id, tags, stars, done) VALUES (%s,%s,'{}',4,true)", (photos[-1], world.pipe.db.owner_of([photos[-1]])[photos[-1]]))
    c.execute('UPDATE public.asset_exif SET rating=4 WHERE "assetId"=%s', (photos[-1],))
    assert heard.look(world.pipe) == 0, "these stars are from here"


def test_the_print_tag_is_a_choice(world, made):  # noqa: F811
    site, trip, photos, album = made
    c, a = world.conn, next(p for p in photos if world.pipe.db.owners_of([p]) == {world.a})
    tag = c.execute("INSERT INTO public.tag (\"userId\", value) VALUES (%s,'Almanac/Print') RETURNING id", (world.a,)).fetchone()[0]
    c.execute('INSERT INTO public.tag_asset ("assetId", "tagId") VALUES (%s,%s)', (a, tag))
    assert heard.look(world.pipe) == 1 and chosen(world, trip, a) == "print"
    c.execute("INSERT INTO almanac.written (asset_id, owner_id, tags, done, at) VALUES (%s,%s,'{Almanac/Print}',true, now() - interval '1 hour')", (a, world.a))
    c.execute("DELETE FROM public.tag_asset")
    assert heard.look(world.pipe) == 1 and chosen(world, trip, a) == "album"
    c.execute("DELETE FROM almanac.written")  # taken away from here
    assert heard.look(world.pipe) == 0


def test_tags_that_immich_lost_are_no_choice_and_are_put_back(world, made):  # noqa: F811
    site, trip, photos, album = made
    c, a = world.conn, next(p for p in photos if world.pipe.db.owners_of([p]) == {world.a})
    ids = {t: c.execute("INSERT INTO public.tag (\"userId\", value) VALUES (%s,%s) RETURNING id", (world.a, t)).fetchone()[0] for t in ("Almanac/Print", "Almanac/Score/8", "Almanac/Score/6")}
    def there(*tags):
        c.execute("DELETE FROM public.tag_asset")
        for t in tags:
            c.execute('INSERT INTO public.tag_asset ("assetId", "tagId") VALUES (%s,%s)', (a, ids[t]))
        return heard.look(world.pipe)
    row = lambda: c.execute("SELECT done, again, tags FROM almanac.written").fetchone()
    settle = lambda: c.execute("UPDATE almanac.written SET done=true, tags='{Almanac/Print,Almanac/Score/8}', at=now() - interval '1 hour'")
    c.execute("UPDATE almanac.trip_asset SET chosen='print' WHERE asset_id=%s", (a,))
    c.execute("INSERT INTO almanac.written (asset_id, owner_id, tags, done) VALUES (%s,%s,'{Almanac/Print,Almanac/Score/8}',true)", (a, world.a))
    assert there() == 0 and row()[:2] == (True, 0), "Immich is still busy with it"
    settle()
    assert there("Almanac/Score/8") == 0 and row()[:2] == (False, 1), "never seen there, so nobody took it off"
    settle()
    assert there("Almanac/Print", "Almanac/Score/8", "Almanac/Score/6") == 0 and row() == (False, 2, ["Almanac/Print", "Almanac/Score/6", "Almanac/Score/8"]), "the old one goes"
    settle()
    assert there("Almanac/Print", "Almanac/Score/8") == 0 and row()[:2] == (True, 2)
    c.execute("UPDATE almanac.written SET again=0")
    assert there() == 0 and chosen(world, trip, a) == "print" and row()[:2] == (False, 1), "all gone at once: lost"
    settle()
    assert there("Almanac/Print", "Almanac/Score/8") == 0
    assert there("Almanac/Score/8") == 1 and chosen(world, trip, a) == "album", "and this was a person"


def test_stars_and_a_caption_that_never_arrived_are_given_again_but_not_if_somebody_took_them_off(world, made):  # noqa: F811
    site, trip, photos, album = made
    c, a = world.conn, next(p for p in photos if world.pipe.db.owners_of([p]) == {world.a})
    c.execute("INSERT INTO almanac.written (asset_id, owner_id, tags, stars, words, done, at) VALUES (%s,%s,'{}',4,'A lake.',true, now() - interval '1 hour')", (a, world.a))
    c.execute("UPDATE public.asset_exif SET rating=NULL, description='' WHERE \"assetId\"=%s", (a,))
    assert heard.look(world.pipe) == 0 and c.execute("SELECT done, words, stars FROM almanac.written").fetchone() == (False, None, 4)
    c.execute("UPDATE almanac.written SET done=true, words='A lake.', again=0")
    c.execute("UPDATE public.asset_exif SET rating=4, description='A lake.' WHERE \"assetId\"=%s", (a,))
    assert heard.look(world.pipe) == 0
    c.execute("UPDATE public.asset_exif SET rating=NULL, description='' WHERE \"assetId\"=%s", (a,))
    assert heard.look(world.pipe) == 0 and c.execute("SELECT done FROM almanac.written").fetchone() == (True,)


def test_a_better_caption_stands_and_the_old_one_comes_back(world, made):  # noqa: F811
    site, trip, photos, album = made
    c, a = world.conn, next(p for p in photos if world.pipe.db.owners_of([p]) == {world.a})
    m, = c.execute("SELECT moment_id FROM almanac.moment_asset WHERE asset_id=%s", (a,)).fetchone()
    c.execute("UPDATE almanac.moment SET sheet_sha='s', allowed_sha='s', upload='allowed' WHERE id=%s", (m,))
    c.execute("INSERT INTO almanac.caption (id, trip_id, part_id, kind, position, moments, photos, owners, builds_on, card, people, sheets) VALUES ('k',%s,%s,'photo',0,%s,%s,%s,'{}','{}','{}',%s)", (trip, trip, [m], [a], [world.a], Jsonb({m: "s"})))
    c.execute("INSERT INTO almanac.caption_text (caption_id, variant, answer, names, signs) VALUES ('k','x','{\"caption\": \"A lake.\"}',false,false)")
    c.execute("INSERT INTO almanac.written (asset_id, owner_id, tags, words, done, at) VALUES (%s,%s,'{}','A lake.',true, now() - interval '1 hour')", (a, world.a))
    c.execute("UPDATE public.asset_exif SET description='The lake where we met' WHERE \"assetId\"=%s", (a,))
    assert heard.look(world.pipe) == 1 and scores.told(c, [trip])[a] == ("k", "The lake where we met") and heard.look(world.pipe) == 0
    i, = c.execute("SELECT id FROM almanac.heard").fetchone()
    site.post("heard", {"id": i, "do": "undo"})
    assert scores.told(c, [trip])[a] == ("k", "A lake.")


def test_the_name_and_text_of_an_album(world, made):  # noqa: F811
    site, trip, photos, album = made
    c = world.conn
    c.execute("UPDATE public.album SET \"albumName\"='Our lake', description='Four days.\n\nPart of “The summer”.\n\nMore in Almanac: https://almanac.example.org/trips?id=1'")
    assert heard.look(world.pipe) == 1 and world.pipe.trip(trip, viewer=world.a)["title"] == "Our lake", "what is added below the text is not a person's"
    assert not albums.behind(c, trip) and heard.look(world.pipe) == 0
    c.execute("UPDATE public.album SET description='Four wet days.'")
    assert heard.look(world.pipe) == 1 and world.pipe.trip(trip, viewer=world.a)["description"] == "Four wet days."
    for x in site.post("heard", {})["done"]:
        site.post("heard", {"id": x["id"], "do": "undo"})
    t = world.pipe.trip(trip, viewer=world.a)
    assert (t["title"], t["description"]) == ("The lake", "Four days.") and t["immich"] == str(album)
    assert world.pipe.trip(trip, viewer=world.b)["immich"] is None, "it is not shared with them"
    c.execute("UPDATE public.album SET \"deletedAt\"=now()")
    assert world.pipe.trip(trip, viewer=world.a)["immich"] is None


def test_likes_and_comments_are_only_told(world, made):  # noqa: F811
    site, trip, photos, album = made
    c = world.conn
    c.execute("INSERT INTO public.activity (\"albumId\", \"userId\", \"assetId\", \"isLiked\") VALUES (%s,%s,%s,true)", (album, world.b, photos[0]))
    c.execute("INSERT INTO public.activity (\"albumId\", \"userId\", \"assetId\", comment) VALUES (%s,%s,%s,'What a day!')", (album, world.b, photos[0]))
    world.pipe.settings = replace(world.pipe.settings, take_changes=True)
    assert heard.look(world.pipe) == 2 and chosen(world, trip, photos[0]) == "album"
    said = {x["what"]: x for x in site.post("heard", {})["open"]}
    assert said["comment"]["now"] == "What a day!"
    site.post("heard", {"id": said["liked"]["id"], "do": "take"})
    site.post("heard", {"id": said["comment"]["id"], "do": "ignore"})
    assert chosen(world, trip, photos[0]) == "print" and site.state()["suggested"] == 0
