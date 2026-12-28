"""Photos others add to an album after it was made: scored and picked, without new labels or texts."""
from datetime import timedelta
from uuid import uuid4

import numpy as np
import pytest
from psycopg.types.json import Jsonb

from almanac import guests, late, work
from almanac.publish import albums
from almanac.web import Site

from test_pipeline import world  # noqa: F401


@pytest.fixture
def made(world):  # noqa: F811
    """A trip of two partners whose album is in Immich, with a link that lets guests add photos."""
    conn, pipe = world.conn, world.pipe
    world.consent(world.a, world.b, world.stranger)
    pipe.build(world.group(), 0)
    tid = pipe.trips(world.group().members, "partners")[0]["id"]
    photos = [a for a, in conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s ORDER BY position", (tid,))]
    album = uuid4()
    conn.execute('INSERT INTO public.album (id, "albumName") VALUES (%s,\'T\')', (album,))
    for u, role in ((world.a, "owner"), (world.b, "editor")):
        conn.execute('INSERT INTO public.album_user ("albumId","userId",role) VALUES (%s,%s,%s)', (album, u, role))
    run = conn.execute("INSERT INTO almanac.run (stage, dry_run) VALUES ('albums',false) RETURNING id").fetchone()[0]
    conn.execute("UPDATE almanac.trip SET title='T', description='' WHERE id=%s", (tid,))
    ids = albums.wanted(conn, tid)[2]  # what was picked, as when Almanac makes an album
    conn.execute("INSERT INTO almanac.change (run_id, owner_id, op, target, after, status) VALUES (%s,%s,'create_album',%s,%s,'applied')", (run, world.a, Jsonb(
        {"trip": tid, "asset_ids": ids, "wanted": ids, "album_id": str(album), "made": {"users": []}}), Jsonb({"title": "T", "description": "", "members": []})))
    conn.execute("UPDATE almanac.trip SET status='published', approved_by=%s, title='T', description='' WHERE id=%s", (world.a, tid))
    conn.execute("INSERT INTO almanac.guest_link (trip_id, name, email, upload, album_id, state, said_by, at) VALUES (%s,'V','v@example.org',true,%s,'made',%s, now() - interval '1 hour')", (tid, album, world.a))
    taken = conn.execute('SELECT "localDateTime" FROM public.asset WHERE id=%s', (photos[len(photos) // 2],)).fetchone()[0]

    def add(owner, n, gap, after=0):
        out = []
        for k in range(n):
            a = world.make.asset(owner, taken=taken + timedelta(minutes=after, seconds=20 * k))
            conn.execute("INSERT INTO public.asset_file (\"assetId\", type, path) VALUES (%s,'preview','/up/small.jpg')", (a,))
            conn.execute('UPDATE public.asset_exif SET latitude=1, longitude=1, city=\'Else\', country=\'Where\' WHERE "assetId"=%s', (a,))
            conn.execute('UPDATE public.asset SET "createdAt" = now() - interval \'10 minutes\' WHERE id=%s', (a,))
            conn.execute('INSERT INTO public.album_asset ("albumId","assetId","createdAt") SELECT %s, id, "createdAt" + make_interval(secs => %s) FROM public.asset WHERE id=%s', (album, gap, a))
            out.append(a)
        return out
    return world, tid, photos, add, album


def test_what_a_guest_adds_is_told_from_what_people_add_themselves(made):
    world, tid, photos, add, _ = made
    by_link, by_owner, by_other = add(world.a, 3, 0.02), add(world.a, 2, 300), add(world.stranger, 2, 60)
    world.make.asset(world.a)
    assert late.look(world.pipe) == 5 and late.look(world.pipe) == 0
    now = dict(world.conn.execute("SELECT asset_id, how FROM almanac.late_photo").fetchall())
    assert now == dict.fromkeys(by_link, "link") | dict.fromkeys(by_other, "album") and not set(by_owner) & set(now)


def test_without_a_link_for_that_nobody_is_a_guest(made):
    world, tid, photos, add, _ = made
    world.conn.execute("DELETE FROM almanac.guest_link")
    add(world.a, 3, 0.02)
    assert late.look(world.pipe) == 0


def test_guests_photos_join_the_trip_and_leave_its_labels_and_texts_alone(made):
    world, tid, photos, add, _ = made
    conn, pipe = world.conn, world.pipe
    before = {m: (sorted(a), sha) for m, a, sha in conn.execute("SELECT m.id, array_agg(a.asset_id::text), m.sheet_sha FROM almanac.moment m JOIN almanac.moment_asset a ON a.moment_id = m.id GROUP BY 1")}
    new = add(world.a, 6, 0.02)
    late.look(pipe)
    pipe._libraries.clear()
    pipe.build(world.group(), 0)
    after = {m: (sorted(a), sha) for m, a, sha in conn.execute("SELECT m.id, array_agg(a.asset_id::text), m.sheet_sha FROM almanac.moment m JOIN almanac.moment_asset a ON a.moment_id = m.id GROUP BY 1")}
    assert {m: after[m] for m in before} == before, "the owner's occasions stay as they were"
    theirs = {a for m in after.keys() - before.keys() for a in after[m][0]}
    assert theirs == {str(a) for a in new}
    assert conn.execute("SELECT count(*) FROM almanac.trip_asset WHERE trip_id=%s AND asset_id = ANY(%s)", (tid, new)).fetchone()[0] > 0
    assert conn.execute("SELECT count(*) FILTER (WHERE late), count(*) FILTER (WHERE NOT late) FROM almanac.trip_moment WHERE trip_id=%s", (tid,)).fetchone()[0] == 1
    p = pipe.library(world.a)
    where = [i for i, a in enumerate(p.rows["id"]) if a in theirs]
    assert all(np.isnan(p.own_place[i, 0]) for i in where), "they do not say where the owner was"
    sets = lambda: {m for m, in conn.execute(f"SELECT m.id {work.SETS}", ([world.a, world.b], 1, [tid]))}
    assert sets() and not sets() & (after.keys() - before.keys())
    assert not albums.behind(conn, tid), "they are in the album already"
    site = Site(pipe, world.a)
    assert site.post("readers", {"trip": tid})["late"] == [{"by": None, "n": 6, "told": False}]
    assert site.post("readers", {"trip": tid, "late": "tell"})["late"][0]["told"] and sets() & (after.keys() - before.keys())
    with pytest.raises(ValueError):
        Site(pipe, world.b).post("readers", {"trip": tid, "late": "mine"})
    assert site.post("readers", {"trip": tid, "late": "mine"})["late"] == [] and late.look(pipe) == 0 and not late.guests(conn, world.a)


@pytest.fixture
def sent(made):
    """Six photos of a guest that wait in an album of their own, some minutes after a photo of the trip."""
    world, tid, photos, add, album = made
    conn, pipe, inbox = world.conn, world.pipe, uuid4()
    conn.execute("UPDATE almanac.trip SET guests_add='look' WHERE id=%s", (tid,))
    conn.execute('INSERT INTO public.album (id, "albumName") VALUES (%s,\'From V\')', (inbox,))
    conn.execute('INSERT INTO public.album_user ("albumId","userId",role) VALUES (%s,%s,\'owner\')', (inbox, world.a))
    link = conn.execute("UPDATE almanac.guest_link SET inbox_id=%s, name='Vera' RETURNING id", (inbox,)).fetchone()[0]
    new = add(world.a, 6, 0.02)
    conn.execute('UPDATE public.album_asset SET "albumId"=%s WHERE "assetId" = ANY(%s)', (inbox, new))

    def sort():
        late.look(pipe)
        pipe._libraries.clear()
        pipe.build(world.group(), 0)
        return {str(x["id"]): x for x in Site(pipe, world.a).post("picks", {"trip": tid})["photos"] if x.get("guest")}
    return world, tid, new, link, inbox, sort


@pytest.mark.parametrize("state", ["proposed", "published"])
def test_what_a_guest_sends_waits_until_somebody_takes_it_in(sent, state):
    world, tid, new, link, inbox, sort = sent
    conn, site = world.conn, Site(world.pipe, world.b)
    conn.execute("UPDATE almanac.trip SET status=%s, title=NULL WHERE id=%s", (state, tid))
    own = world.make.asset(world.a)  # the owner's own photo, put in there by hand
    conn.execute('INSERT INTO public.album_asset ("albumId","assetId","createdAt") VALUES (%s,%s,now() + interval \'5 minutes\')', (inbox, own))
    got = sort()
    assert got and set(got) <= {str(a) for a in new} and conn.execute("SELECT count(*) FROM almanac.late_photo WHERE guest=%s AND waits", (link,)).fetchone()[0] == 6
    assert all(x["guest"]["name"] == "Vera" and x["guest"]["waits"] and x["chosen"] in (None, "more") for x in got.values())
    inside = lambda: set(albums.wanted(conn, tid)[2]) & {str(a) for a in new}
    assert not inside() and all(x["lost"]["why"] == "guest" for x in got.values() if "lost" in x)
    assert inbox in world.pipe.own_albums()
    one = next(iter(got))
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("takein", {"trip": tid, "photos": [one], "into": True})
    with pytest.raises(ValueError):  # only what a guest sent
        site.post("takein", {"trip": tid, "photos": [str(conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s AND asset_id <> ALL(%s) LIMIT 1", (tid, new)).fetchone()[0])], "into": True})
    site.post("takein", {"trip": tid, "photos": [one], "into": True})
    assert inside() == {one} and (state == "proposed" or albums.behind(conn, tid)), "the album in Immich does not have it yet"
    if len(got) > 1:
        other = list(got)[1]
        site.post("takein", {"trip": tid, "photos": [other], "into": False})
    for _ in range(2):
        got = sort()
        assert inside() == {one} and not got[one]["guest"]["waits"]
    assert late.look(world.pipe) == 0


def test_a_guests_photo_is_in_no_new_trip_by_itself(sent):
    """Also not where nobody decided yet: it would go into an album of the owner's, and the owner never saw it."""
    world, tid, new, link, inbox, sort = sent
    world.conn.execute("UPDATE almanac.trip SET status='proposed', title=NULL WHERE id=%s", (tid,))
    sort()
    assert not world.conn.execute("SELECT 1 FROM almanac.trip_asset WHERE asset_id = ANY(%s) AND chosen IS NOT NULL", (new,)).fetchall()
