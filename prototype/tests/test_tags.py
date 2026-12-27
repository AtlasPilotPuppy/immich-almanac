"""Looking through tags and correcting them: a person's word wins, and only who was there may say it."""
from uuid import UUID, uuid4

import numpy as np
import pytest
from psycopg.types.json import Jsonb
from test_frames import burst
from test_pipeline import world  # noqa: F401
from test_pipeline import HOME, work

from almanac import choose, detect, profile, tags
from almanac.similarity import frames
from almanac.web import Site


def laid(world):  # noqa: F811
    raw, first, (sharp, last), others = burst(world)
    world.consent(world.a, world.b)
    world.pipe.build(world.group(), 20)
    trip = world.pipe.trips(world.group().members, "partners")[0]["id"]
    mid = world.conn.execute("SELECT moment_id FROM almanac.moment_asset WHERE asset_id=%s", (sharp,)).fetchone()[0]
    return trip, mid, raw, first, sharp, last, others


def test_the_tags_of_a_trip_are_shown_with_who_said_so(world, dsn):  # noqa: F811
    trip, mid, raw, first, sharp, last, _ = laid(world)
    sheets = dict(world.conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE sheet_sha IS NOT NULL").fetchall())
    world.pipe.look({world.a, world.b}, sheets, [])
    work(world, dsn)
    site = Site(world.pipe, world.a)
    said = site.post("tags", {"trip": trip})
    assert said["change"] and said["all"] == said["found"] == len(said["sets"])
    one = next(s for s in said["sets"] if s["id"] == mid)
    assert one["asked"] == 2 and not one["typed"] and any(t["on"] and t["by"] == ["x", "y"] for t in one["tags"] if t["list"] == "activity")
    photo = next(x for x in one["photos"] if x["id"] == str(sharp))
    assert photo["frames"][0] == str(sharp) and set(photo["frames"]) == {str(sharp), str(first), str(last)} and photo["kind"]  # the RAW is not listed
    assert str(raw) not in str(one["photos"])
    # Corrected, it stands alone; taken back, the models count again.
    site.post("tag", {"set": mid, "labels": {"activity": ["trail/hiking"], "light": []}})
    now = next(s for s in site.post("tags", {"trip": trip})["sets"] if s["id"] == mid)
    assert now["typed"] and [t["key"] for t in now["tags"] if t["on"]] == ["trail/hiking"]
    assert detect.labels(detect.current(world.conn, mid))["activity"]["yes"] == ["trail/hiking"]
    # No tag at all is an answer where models said something, and none where nobody did: it would keep them from being asked.
    none = {"activity": [], "light": []}
    site.post("tag", {"set": mid, "labels": none})
    assert detect.current(world.conn, mid)["person"] == none
    other = next(s["id"] for s in said["sets"] if s["id"] != mid)
    world.conn.execute("DELETE FROM almanac.answer WHERE moment_id=%s", (other,))
    site.post("tag", {"set": other, "labels": {"activity": ["trail/hiking"]}})
    assert "person" in detect.current(world.conn, other)
    site.post("tag", {"set": other, "labels": none})
    assert not detect.current(world.conn, other)
    site.post("tag", {"set": mid, "labels": None})
    assert not next(s for s in site.post("tags", {"trip": trip})["sets"] if s["id"] == mid)["typed"]
    for bad in ({}, {"activity": ["no/such"]}, {"nothing": []}, {"activity": "trail/hiking"}, {"seen": ["x"]}):
        with pytest.raises(ValueError):
            site.post("tag", {"set": mid, "labels": bad})


def test_marks_choose_the_frame_and_what_is_left_out(world):  # noqa: F811
    trip, mid, raw, first, sharp, last, others = laid(world)
    site = Site(world.pipe, world.a)
    album = lambda: {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (trip,))}

    def again():
        vecs = world.pipe.library(world.a).vecs
        world.pipe._libraries.clear()
        world.pipe.library(world.a).vecs = vecs
        world.pipe.build(world.group(), 0)
    assert sharp in album() and others[0] in album()
    site.post("mark", {"photo": str(first), "said": {"top": True}})
    site.post("mark", {"photo": str(last), "said": {"top": True}})  # only one frame can stand for a picture
    site.post("mark", {"photo": str(others[0]), "said": {"keep": "out", "kind": "landscape"}})
    again()
    assert last in album() and not album() & {raw, first, sharp, others[0]}
    assert world.conn.execute("SELECT count(*) FROM almanac.photo_mark WHERE said ? 'top'").fetchone()[0] == 1
    shown = {x["id"]: x for s in site.post("tags", {"trip": trip})["sets"] for x in s["photos"]}
    assert shown[str(others[0])]["kind"] == "landscape" and shown[str(others[0])]["said"]["keep"] == "out"  # still there to change one's mind
    site.post("mark", {"photo": str(last), "said": {"keep": "out"}})
    site.post("mark", {"photo": str(others[0]), "said": None})
    again()
    assert sharp in album() and last not in album() and others[0] in album()
    for bad in ({}, {"keep": "super"}, {"top": False}, {"kind": "x"}, {"more": 1}, []):
        with pytest.raises(ValueError):
            site.post("mark", {"photo": str(sharp), "said": bad})


def test_a_frame_to_leave_out_is_never_the_best_one():
    said = lambda x: {"part": x, "all": x, "whole": x, "faces": []}
    assert frames.best_first([0, 1, 2], [-1, 0, 0], "landscape", [said(9), said(1), said(2)]) == [2, 0, 1]
    assert frames.best_first([0, 1], [-1, -1], "landscape", [None, None]) == [0, 1]


def test_tags_are_only_for_who_may_see_the_photos(world):  # noqa: F811
    trip, mid, _, _, sharp, *_ = laid(world)
    partner = Site(world.pipe, world.b)
    assert partner.post("tags", {"trip": trip})["change"] and partner.picture(f"tag/{sharp}.jpg") and partner.picture(f"quality/{sharp}.jpg")
    for who in (world.c, world.stranger):
        other = Site(world.pipe, who)
        assert other.picture(f"tag/{sharp}.jpg") is None and other.picture(f"quality/{sharp}.jpg") is None
        for path, body in (("tags", {"trip": trip}), ("tag", {"set": mid, "labels": {"activity": []}}), ("mark", {"photo": str(sharp), "said": {"keep": "out"}})):
            with pytest.raises(ValueError):
                other.post(path, body)
    partner.post("tags", {"trip": trip})  # just listed: what may be seen is asked again all the same
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='kept private' WHERE asset_id=%s", (sharp,))
    assert partner._listed[sharp] and partner.picture(f"tag/{sharp}.jpg") is None
    site = Site(world.pipe, world.a)
    assert site.picture(f"tag/{sharp}.jpg") is None and str(sharp) not in str(site.post("tags", {"trip": trip}))
    with pytest.raises(ValueError):
        site.post("mark", {"photo": str(sharp), "said": {"keep": "out"}})
    world.conn.execute('DELETE FROM public.partner WHERE "sharedById"=%s', (world.a,))
    assert Site(world.pipe, world.b).picture(f"tag/{sharp}.jpg") is None
    world.conn.execute("UPDATE almanac.moment_asset SET left_out=NULL WHERE asset_id=%s", (sharp,))
    assert partner.picture(f"tag/{sharp}.jpg") is None  # no longer shared


def test_the_server_says_soft_only_of_the_softest_of_a_kind():
    said = lambda x, light=0.5: {"part": x, "all": x, "whole": x, "faces": [], "light": light, "white": 0.0, "black": 0.0}
    assert tags.guess("landscape", said(1), {"landscape": 2.0}) == {"focus": "soft", "light": "good"}
    assert tags.guess("landscape", said(3, 0.1), {"landscape": 2.0}) == {"focus": "sharp", "light": "dark"}
    assert tags.guess("landscape", said(3), {}) == {"light": "good"} and tags.guess("stars", said(0, 0.01), {"stars": 5}) == {} and tags.guess(None, None, {}) == {}


def test_a_new_sheet_ends_the_go_ahead_and_the_models_are_asked_again(world, dsn):  # noqa: F811
    trip, mid, *_ = laid(world)
    conn, pipe = world.conn, world.pipe
    sha, tiles = conn.execute("SELECT sheet_sha, tiles FROM almanac.moment WHERE id=%s", (mid,)).fetchone()
    pipe.look({world.a}, {mid: sha}, [])
    work(world, dsn)
    assert set(detect.asked(conn, mid)) == {"x", "y"}
    conn.execute("UPDATE almanac.answer SET tiles=NULL")  # from the time before tiles were kept
    assert detect.asked(conn, mid) == {} and set(detect.current(conn, mid)) == {"x", "y"}
    assert pipe.prepare([mid]) == 0 and pipe.redraw([mid]) == 1
    assert conn.execute("SELECT upload, allowed_sha, sheet_sha IS NOT NULL FROM almanac.moment WHERE id=%s", (mid,)).fetchone() == ("waiting", None, True)
    assert mid in {s["id"] for s in Site(pipe, world.a).sets()}
    pipe.db.thumbnails = lambda ids: [None] * len(ids)  # the files are gone: no old sheet stays to be allowed
    assert pipe.redraw([mid]) == 0 and mid not in {s["id"] for s in Site(pipe, world.a).sets()}


def shared_album(world, *people):  # noqa: F811
    album = uuid4()
    world.conn.execute('INSERT INTO public.album (id, "albumName", description) VALUES (%s,\'Lake\',\'\')', (album,))
    for n, u in enumerate(people):
        world.conn.execute('INSERT INTO public.album_user ("albumId","userId",role) VALUES (%s,%s,%s)', (album, u, "owner" if n == 0 else "editor"))
    world.conn.execute("""INSERT INTO public.album_asset ("albumId","assetId") SELECT %s, id FROM public.asset
        WHERE "ownerId" = ANY(%s) AND "localDateTime"::date IN ('2023-06-01','2023-06-02')""", (album, list(people)))
    for n in range(40):  # so that the trip is not simply the whole album
        i = world.photo(people[1], n % 25, HOME, "Hometown", "Home", minutes=n + 5)
        world.conn.execute('INSERT INTO public.album_asset ("albumId","assetId") VALUES (%s,%s)', (album, i))


def test_people_of_an_album_only_look_and_get_no_words_of_the_owner(world):  # noqa: F811
    own = {"own_x": {"name": "Secret club", "activities": {"meet": "secret meeting"}}}
    profile.save(world.conn, world.a, profile.Profile(consent=True, own=own))
    shared_album(world, world.a, world.b, world.stranger)
    world.pipe.tagger.text = lambda phrases: np.eye(512, dtype=np.float32)[: len(phrases)] * 0.5
    for g in world.pipe.groups_of(world.a):
        world.pipe.build(g, 0)
    trip = world.pipe.trips(world.group("album").members, "album")[0]["id"]
    sets = [m for m, in world.conn.execute("SELECT x.moment_id FROM almanac.trip_moment x JOIN almanac.moment m ON m.id = x.moment_id WHERE x.trip_id=%s AND m.owner_id=%s", (trip, world.a))]
    for m in sets:
        for who in ("x", "y"):
            world.conn.execute("INSERT INTO almanac.answer (moment_id, photos, source, answer) SELECT %s, array_agg(asset_id), %s, %s FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL",
                               (m, who, Jsonb({"activity": ["own_x/meet", "trail/camping"], "seen": "The secret club meets."}), m))
    other = Site(world.pipe, world.stranger)
    said = other.post("tags", {"trip": trip})
    assert sets and {s["id"] for s in said["sets"]} >= set(sets) and not said["change"] and not any(s["change"] for s in said["sets"])
    assert "camping" in str(said) and "secret" not in str(said).lower() and "own_x" not in str(said)
    photo = next(s for s in said["sets"] if s["id"] == sets[0])["photos"][0]["id"]
    assert other.picture(f"tag/{photo}.jpg")
    for path, body in (("tag", {"set": sets[0], "labels": {"activity": []}}), ("tag", {"set": sets[0], "labels": None}), ("mark", {"photo": photo, "said": {"keep": "out"}})):
        with pytest.raises(ValueError):
            other.post(path, body)
    # What a person said of photos taken out since is not told either.
    world.conn.execute("DELETE FROM almanac.answer WHERE moment_id = ANY(%s)", (sets,))
    left = world.conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s ORDER BY position LIMIT 1", (sets[0],)).fetchone()[0]
    tags.correct(world.pipe, sets[0], {"activity": ["trail/hiking"]})
    assert "trail/hiking" in str(other.post("tags", {"trip": trip}))
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='kept private' WHERE asset_id=%s", (left,))
    assert "trail/hiking" not in str(other.post("tags", {"trip": trip}))


def test_a_partners_own_word_goes_on_no_photo_that_others_read(world):  # noqa: F811
    trip, mid, *_ = laid(world)
    owner = world.conn.execute("SELECT owner_id FROM almanac.moment WHERE id=%s", (mid,)).fetchone()[0]
    other = world.b if owner == world.a else world.a
    own = {"own_x": {"name": "Secret club", "activities": {"meet": "secret meeting"}}}
    profile.save(world.conn, other, profile.Profile(consent=True, own=own))
    site, say = Site(world.pipe, other), {"set": mid, "labels": {"activity": ["own_x/meet"]}}
    site.post("tag", say)  # the two share with nobody else
    assert "own_x/meet" in str(site.post("tags", {"trip": trip})["sets"])
    world.conn.execute('INSERT INTO public.partner ("sharedById","sharedWithId","inTimeline") VALUES (%s,%s,true),(%s,%s,true) ON CONFLICT DO NOTHING', (owner, world.c, world.c, owner))
    site = Site(world.pipe, other)
    assert world.pipe.word_givers(owner) == {owner}
    with pytest.raises(ValueError):
        site.post("tag", say)
    now = next(s for s in site.post("tags", {"trip": trip})["sets"] if s["id"] == mid)
    assert "activity:own_x/meet" in now["closed"] and not any(t["key"] == "own_x/meet" for t in now["tags"])
    site.post("tag", {"set": mid, "labels": {"light": []}})  # and one said before is not kept
    assert "own_x" not in str(world.conn.execute("SELECT answer FROM almanac.answer WHERE moment_id=%s AND source='person'", (mid,)).fetchone())


def test_typed_words_are_sent_only_while_their_author_agrees(world):  # noqa: F811
    from test_captions import TRAVEL, Writer, run, written

    from almanac import compose
    conn, tid = world.conn, written(world)
    writer = Writer()
    run(world, writer)
    mid, owner = conn.execute("SELECT m.id, m.owner_id FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id WHERE x.trip_id=%s AND m.upload='allowed' ORDER BY m.starts_at LIMIT 1", (tid,)).fetchone()
    other = world.b if owner == world.a else world.a
    own = {"own_x": {"name": "Secret club", "activities": {"meet": "secret meeting"}}}
    agree = lambda yes: profile.save(conn, other, profile.Profile(consent=yes, own=own))
    agree(True)
    tags.correct(world.pipe, mid, {"activity": ["own_x/meet"]})
    conn.execute("UPDATE almanac.trip SET title='Grandest outing', typed=true, typed_by=%s WHERE id=%s", (owner, tid))  # saved last by one, but the other may have written it
    made = compose.Composer(world.pipe)
    rows = lambda: conn.execute("SELECT card::text, owners, moments, kind FROM almanac.caption WHERE trip_id=%s", (tid,)).fetchall()
    made.compose(tid)
    told = [r for r in rows() if "secret meeting" in r[0]]
    assert told and all(other in r[1] for r in told)  # their yes is needed for the text as well
    assert any("Grandest outing" in r[0] and {owner, other} <= set(r[1]) for r in rows() if r[3] == "album")
    # Taken back after the card was laid out: it is not sent. Laid out again, it does not hold the words.
    agree(False)
    made.ask(tid, *TRAVEL)
    n = len(writer.asked)
    run(world, writer)
    assert not any("secret meeting" in r.text or "Grandest" in r.text for _, r in writer.asked[n:])
    agree(True)
    conn.execute("DELETE FROM almanac.job WHERE kind='caption'")
    made.ask(tid, *TRAVEL)
    run(world, writer)
    assert any("secret meeting" in r.text for _, r in writer.asked[n:])
    agree(False)
    made.compose(tid)
    assert rows() and not any("secret meeting" in r[0] or "own_x" in r[0] or "Grandest" in r[0] for r in rows())


def test_a_person_decides_what_goes_into_the_album_and_what_is_printed(world, monkeypatch):  # noqa: F811
    trip, mid, raw, first, sharp, last, others = laid(world)
    site, conn = Site(world.pipe, world.a), world.conn
    made = lambda: {str(a) for a, in conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s AND (chosen IS NOT NULL OR value IS NULL)", (trip,))}
    said = site.post("picks", {"trip": trip})
    assert said["change"] and {x["id"] for x in said["photos"] if x["chosen"]} == made() != set()  # those nobody has judged are in
    # Judged now, and all dull: only what a person wants.
    monkeypatch.setattr(choose, "look", lambda pipe, members, source, ids: {i: choose.Photo(i, None, "place", 3, "server") for i in ids})
    site.post("pick", {"photo": str(sharp), "chosen": "print"})
    choose.run(world.pipe, [trip])
    assert made() == {str(sharp)}
    now = world.pipe.trip(trip, viewer=world.a)
    assert (now["chosen"], now["prints"]) == (1, 1)
    assert next(x for x in site.post("picks", {"trip": trip})["photos"] if x["id"] == str(sharp))["why"][0] == "You chose it"
    site.post("pick", {"photo": str(others[0]), "chosen": "album"})
    site.post("pick", {"photo": str(sharp), "chosen": None})
    choose.run(world.pipe, [trip])
    assert made() == {str(others[0])}
    site.post("pick", {"photo": str(others[0]), "chosen": None})
    with pytest.raises(ValueError):  # an album of nothing
        world.pipe.decide(trip, world.group().members, "approve", "T", "", by=world.a)
    for who, photo, chosen in ((site, sharp, "super"), (Site(world.pipe, world.stranger), sharp, "album"), (site, uuid4(), "album")):
        with pytest.raises(ValueError):
            who.post("pick", {"photo": str(photo), "chosen": chosen})
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("picks", {"trip": trip})
    # Only those with a face in the owner's own library hear who it is.
    conn.execute("UPDATE almanac.trip_asset SET chosen='print', why='{print:family,album:good,family,trip}' WHERE trip_id=%s", (trip,))
    of = {str(a): o for a, o in conn.execute('SELECT id, "ownerId" FROM public.asset')}
    for x in site.post("picks", {"trip": trip})["photos"]:
        assert ("family" in str(x["why"]).lower()) == (of[x["id"]] == world.a)


def test_a_person_scores_a_photo_and_takes_one_out_of_the_prints(world):  # noqa: F811
    trip, mid, raw, first, sharp, last, others = laid(world)
    site, conn = Site(world.pipe, world.a), world.conn
    conn.execute("UPDATE almanac.trip_asset SET chosen='print', value=8, facts=jsonb_build_object('quality', 6, 'feeling', 5, 'by', 'models', 'owner', %s::text) WHERE trip_id=%s AND asset_id=%s", (str(world.a), trip, sharp))
    now = lambda: next(x for x in site.post("picks", {"trip": trip})["photos"] if x["id"] == str(sharp))
    said = lambda: conn.execute("SELECT said FROM almanac.photo_mark WHERE asset_id=%s AND said_by=%s", (sharp, world.a)).fetchone()[0]
    site.post("pick", {"photo": str(sharp), "score": 9, "feeling": 8})
    assert (now()["chosen"], now()["quality"], now()["feeling"], now()["by"]) == ("print", 9, 8, "you") and "keep" not in said()
    why = site.post("why", {"trip": trip, "photo": str(sharp)})
    assert why["said"] == {"score": 9, "feeling": 8} and why["quality"] == 9
    # Somebody who only looks gets neither the words of the models nor what the others said; and a guest's photo keeps its sentence to itself.
    conn.execute("INSERT INTO almanac.photo_score (asset_id, owner_id, user_id, standing, allowed_to, allowed_what, ask, names, versions, sha, draft) VALUES (%s,%s,%s,false,'{p}','x','{}','{}',%s,'s',%s)",
                 (sharp, world.a, world.a, [sharp], '{"score": 6, "feeling": 5, "why": "A secret.", "scores": {"light": 6}, "expresses": []}'))
    assert choose.detail(world.pipe, world.b, trip, sharp)["says"] == "A secret."
    looks = choose.detail(world.pipe, world.b, trip, sharp, looks=True)
    assert not looks["said"] and not looks["says"] and not looks["scores"] and not looks["models"] and looks["occasion"] is None
    conn.execute("UPDATE almanac.trip_asset SET facts = facts || jsonb_build_object('owner', %s::text) WHERE asset_id=%s", (str(world.stranger), sharp))
    theirs = choose.detail(world.pipe, world.b, trip, sharp)
    assert theirs["says"] is None and theirs["scores"] == {"light": 6}
    assert choose.detail(world.pipe, world.a, trip, sharp, looks=True)["says"] == "A secret.", "their own photo"
    site.post("pick", {"photo": str(sharp), "chosen": "album"})  # in the album, and no print
    assert now()["chosen"] == "album" and said() == {"score": 9, "feeling": 8, "keep": "album", "print": False}
    choose.run(world.pipe, [trip])
    assert now()["chosen"] == "album"
    site.post("pick", {"photo": str(sharp), "chosen": "print"})
    assert now()["chosen"] == "print" and "print" not in said()
    for bad in ({"score": 11}, {"feeling": "much"}):
        with pytest.raises(ValueError):
            site.post("pick", {"photo": str(sharp), **bad})
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("why", {"trip": trip, "photo": str(sharp)})


def test_a_person_corrects_the_reasons_the_tags_and_how_much_it_mattered(world):  # noqa: F811
    trip, mid, raw, first, sharp, last, others = laid(world)
    site, conn = Site(world.pipe, world.a), world.conn
    conn.execute("UPDATE almanac.trip_asset SET chosen='album', value=6.5, why='{album:good,trip}', facts=jsonb_build_object('quality', 6, 'kind', 'place', 'weight', 1, 'by', 'models', 'owner', %s::text) WHERE trip_id=%s AND asset_id=%s", (str(world.a), trip, sharp))
    now = lambda: site.post("why", {"trip": trip, "photo": str(sharp)})
    on = lambda d: {x["key"] for x in d["reasons"] if x["on"]}
    say = lambda **x: site.post("pick", {"photo": str(sharp), **x})
    assert on(now()) == {"trip"} and now()["value"] == 6.5 and not now()["weighed"]
    say(reasons={"closest": True, "celebration": True, "trip": False})
    d = now()
    assert on(d) == {"closest", "celebration"} and d["value"] == 8 and {x["key"] for x in d["reasons"] if x["you"]} == {"closest", "celebration", "trip"}
    assert next(x for x in site.post("picks", {"trip": trip})["photos"] if x["id"] == str(sharp))["why"][0] == "A good photo", "how it came into the album stays"
    say(reasons={"celebration": None, "trip": None})
    assert on(now()) == {"closest", "trip"}, "taken back, it is as it was"
    say(kind="group", feeling=5)
    assert now()["kind"] == "group"
    say(kind=None, reasons=None)
    assert now()["kind"] == "place" and on(now()) == {"trip"}
    assert conn.execute("SELECT said FROM almanac.photo_mark WHERE asset_id=%s", (sharp,)).fetchone()[0] == {"feeling": 5}
    # The occasion: for all of its photos, and "one of the big occasions" goes with it.
    say(weight=3)
    d = now()
    assert (d["weight"], d["weighed"]) == (3, True) and "highlight" in on(d)
    say(weight=None)
    assert (now()["weight"], now()["weighed"]) == (1, False) and "highlight" not in on(now())
    for bad in ({"reasons": {"luck": True}}, {"reasons": {"trip": "yes"}}, {"weight": 4}, {"kind": "selfie"}):
        with pytest.raises(ValueError):
            say(**bad)
    # It holds when the choice is made again, on every trip and as often as one likes.
    say(weight=2.5, reasons={"celebration": True, "trip": False})
    for _ in range(2):
        choose.run(world.pipe, [trip])
        assert {"celebration", "highlight"} <= on(now()) and "trip" not in on(now()) and now()["weight"] == 2.5
    say(weight=None, reasons=None)
    assert "trip" in on(now()) and not {"celebration", "highlight"} & on(now())
    # The tags of just this occasion, for the window with the photo.
    one, = site.post("tags", {"trip": trip, "photo": str(sharp)})["sets"]
    assert one["change"] and str(sharp) in {a for x in one["photos"] for a in x["frames"]}
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("pick", {"photo": str(sharp), "weight": 0})


def test_a_choice_holds_for_a_photo_nobody_can_judge_and_while_an_update_runs(world, monkeypatch):  # noqa: F811
    trip, mid, raw, first, sharp, last, others = laid(world)
    site, conn, members = Site(world.pipe, world.a), world.conn, world.group().members
    row = lambda a: conn.execute("SELECT chosen, value IS NULL FROM almanac.trip_asset WHERE trip_id=%s AND asset_id=%s", (trip, a)).fetchone()
    site.post("pick", {"photo": str(sharp), "chosen": None})
    # Laid out anew, and then nothing can be found out about any photo: it is still out, the others are in.
    monkeypatch.setattr(choose, "look", lambda *_: {})
    vecs = world.pipe.library(world.a).vecs
    world.pipe.build(world.group(), 0)
    assert row(sharp) == (None, False) and row(others[0]) == (None, True)
    # No local model, no measurements: look() itself still knows the choice.
    monkeypatch.undo()
    world.pipe.library(world.a).vecs = vecs
    monkeypatch.setattr(choose.quality, "kinds", lambda *_: (_ for _ in ()).throw(RuntimeError("no model")))
    conn.execute("DELETE FROM almanac.quality")
    known = choose.look(world.pipe, members, "partners", [str(sharp), str(others[0])])
    assert set(known) == {str(sharp)} and known[str(sharp)].said == "keep"

    # While an update looks, a person chooses, and then approves: both stand.
    def meanwhile(then):
        def look(pipe, members, source, ids):
            then()
            return {i: choose.Photo(i, None, "place", 9, "models", cm=(30, 20)) for i in ids}
        monkeypatch.setattr(choose, "look", look)
        choose.run(world.pipe, [trip])
    meanwhile(lambda: site.post("pick", {"photo": str(others[0]), "chosen": None}))
    assert row(others[0]) == (None, False) and row(sharp) == (None, False)
    before = conn.execute("SELECT asset_id, chosen, value FROM almanac.trip_asset WHERE trip_id=%s ORDER BY 1", (trip,)).fetchall()
    conn.execute("UPDATE almanac.trip_asset SET chosen='album', value=1 WHERE trip_id=%s", (trip,))
    meanwhile(lambda: world.pipe.decide(trip, members, "approve", "T", "", by=world.a))
    assert before and conn.execute("SELECT count(*) FROM almanac.trip_asset WHERE trip_id=%s AND (chosen, value) IS DISTINCT FROM ('album', 1::real)", (trip,)).fetchone()[0] == 0


def test_a_choice_counts_only_in_trips_where_that_person_may_choose(world):  # noqa: F811
    trip, mid, *_ = laid(world)
    conn, members = world.conn, world.group().members
    theirs, = conn.execute("SELECT a.asset_id FROM almanac.trip_asset a JOIN almanac.moment_asset x USING (asset_id) JOIN almanac.moment m ON m.id = x.moment_id WHERE a.trip_id=%s AND m.owner_id=%s LIMIT 1",
                           (trip, world.b)).fetchone()
    for tid, source, who in (("shared", "album", [world.a, world.b, world.stranger]), ("alone", "own", [world.b])):  # the same photo in other people's trips
        conn.execute("INSERT INTO almanac.trip (id, members, source, first_day, last_day, facts, kind) SELECT %s, %s, %s, first_day, last_day, facts, kind FROM almanac.trip WHERE id=%s", (tid, who, source, trip))
        conn.execute("INSERT INTO almanac.trip_asset (trip_id, asset_id, position, chosen, value) VALUES (%s,%s,1,'album',6)", (tid, theirs))
    chosen = lambda: dict(conn.execute("SELECT trip_id, chosen FROM almanac.trip_asset WHERE asset_id=%s", (theirs,)).fetchall())
    Site(world.pipe, world.a).post("pick", {"photo": str(theirs), "chosen": None})  # a partner's photo: only on the trip they share
    assert chosen() == {trip: None, "shared": "album", "alone": "album"}
    said = lambda who, source: choose.words(conn, who, source, [theirs])
    assert said(members, "partners") and not said([world.a, world.b, world.stranger], "album") and not said([world.b], "own")
    choose.pick(world.pipe, world.b, world.b, theirs, "print")  # the owner's word counts wherever the photo is
    assert set(chosen().values()) == {"print"} and said([world.a, world.b, world.stranger], "album") and said([world.b], "own")
