import numpy as np

from almanac.moments import origin
from almanac.moments.timeline import DAY, NIGHT, fill
from almanac.moments.trips import Photos, day_trips, own_trips

HOME, FAR, NONE = (40.0, -100.0), (30.0, 31.0), (np.nan, np.nan)
MINE, THEIRS = "Apple iPhone 17 Pro", "Apple iPhone 13"


def library(*spots):
    """spots: (day, hour, place, file, camera), after forty days at home with the person's own camera."""
    spots = sorted([(d, h, HOME, "IMG_1.HEIC", MINE) for d in range(40) for h in (1, 9)] + list(spots), key=lambda s: s[:2])
    when = np.array([d * DAY + NIGHT + h * 3600 for d, h, *_ in spots], float)
    place = np.array([s[2] for s in spots], float)
    rows = {"id": [str(n) for n in range(len(spots))], "file": [s[3] for s in spots], "camera": [s[4] for s in spots],
            "utc": list(when), "when": list(when), "filetime": [False] * len(spots), "folder_year": [None] * len(spots), "redated": [False] * len(spots), **{c: ["Somewhere"] * len(spots) for c in ("city", "state", "country")}}
    p = Photos(rows, when, place, fill(when, place), ((when - NIGHT) // DAY).astype(int))
    origin.sort_out(p)
    return p


def test_pictures_somebody_sent_do_not_move_their_receiver():
    sent = [(d, 5, FAR, f"IMG_53{d}.jpeg", MINE) for d in (45, 46)] + [(45, 6, NONE, "8A1B.jpg", None)]
    p = library((45, 2, HOME, "IMG_2.HEIC", MINE), (46, 9, HOME, "IMG_3.HEIC", MINE), *sent)
    assert own_trips(p)[0] == []
    assert sorted(x for x in p.guest if x) == [origin.UNPLACED, origin.ELSEWHERE, origin.ELSEWHERE]
    assert all(p.rows["city"][i] is None for i in range(len(p)) if p.guest[i] == origin.ELSEWHERE)


def test_a_sent_picture_never_sets_the_place_even_when_nothing_contradicts_it():
    p = library(*((d, 5, NONE, "IMG_2.HEIC", MINE) for d in (50, 51)), *((d, 6, FAR, "IMG_9.jpeg", THEIRS) for d in (50, 51)))
    assert own_trips(p)[0] == []


def test_a_friends_original_places_photos_that_have_no_place():
    p = library(*((d, h, NONE, "IMG_2.HEIC", MINE) for d in (50, 51, 52) for h in range(1, 9)),
                *((d, 6, FAR, "IMG_9.HEIC", THEIRS) for d in (50, 51)))
    assert own_trips(p)[0] == [(50, 51)] and not any(p.guest)


def test_but_not_where_nobody_could_have_been_in_time():
    p = library((39, 20, HOME, "IMG_1.HEIC", MINE), (40, 2, NONE, "IMG_2.HEIC", MINE), (40, 1, FAR, "IMG_9.HEIC", THEIRS))
    assert (p.guest == origin.ELSEWHERE).sum() == 1


def test_a_sent_picture_taken_beside_them_may_join():
    p = library(*((d, 3, FAR, "IMG_2.HEIC", MINE) for d in (50, 51)), (50, 4, FAR, "IMG_9.jpeg", THEIRS))
    assert own_trips(p)[0] == [(50, 51)] and not any(p.guest)


def test_a_library_without_camera_details_keeps_its_places():
    when = np.arange(4) * float(DAY) + NIGHT
    place = np.array([HOME] * 4)
    p = Photos({"id": list("abcd"), "file": ["x.jpg"] * 4, "camera": [None] * 4, "utc": list(when), "when": list(when), "filetime": [False] * 4, "folder_year": [None] * 4, "redated": [False] * 4}, when, place, place, np.arange(4))
    origin.sort_out(p)
    assert not any(p.guest) and not np.isnan(p.place).any()


def test_a_sent_picture_is_believed_where_the_place_is_settled_a_day_away():
    p = library(*((d, h, NONE, "IMG_2.HEIC", MINE) for d in (50, 51, 52) for h in range(1, 5)),
                (51, 6, FAR, "IMG_9.HEIC", THEIRS), (52, 6, FAR, "IMG_9.jpeg", THEIRS))
    assert own_trips(p)[0] == [(51, 52)] and not any(p.guest)


def test_scans_of_old_photos_belong_to_no_day():
    p = library((45, 3, FAR, "scan_2_1_p3_1_orig.jpg", None), (45, 4, FAR, "IMG_4.jpg", "Shoebox Photo Archiver corrected"))
    assert [x for x in p.guest if x] == [origin.SCANNED] * 2 and own_trips(p)[0] == []


def test_a_scan_that_somebody_dated_belongs_to_the_day_of_the_picture():
    rows = {"file": ["scan_1.jpg", "scan_2.jpg", "IMG_1.jpg"], "camera": [None, "Shoebox", MINE], "redated": [True, False, True]}
    undated, dated = origin.scans(rows)
    assert dated.tolist() == [True, False, False] and undated.tolist() == [False, True, False]
    p = library((45, 3, NONE, "scan_19700301.jpg", None), (45, 4, NONE, "scan_2.jpg", None))
    p.rows["redated"][-2] = True
    origin.sort_out(p)
    assert list(p.guest[-2:]) == [None, origin.SCANNED]


def test_files_dated_when_they_were_unpacked_are_not_believed():
    # Day 45 of 1970 is 15 February. Names and folders say otherwise; the nameless ones came with them.
    n = 60
    rows = {"file": [f"IMG-1969061{k % 10}-WA000{k % 7}.jpg" if k < 40 else f"picture {k}.jpg" for k in range(n)], "camera": [None] * n,
            "filetime": [True] * n, "folder_year": [None] * n, "when": [45 * DAY + k * 60 for k in range(n)]}
    day = np.full(n, 45)
    assert origin.misdated(rows, day).all()
    # A few photos that keep their file's time, named for the same day, are ordinary.
    few = {k: v[:20] for k, v in rows.items()} | {"file": ["IMG_19700215_1200.jpg"] * 20}
    assert not origin.misdated(few, day[:20]).any()
    assert origin.day_in_name("IMG_19700231_1.jpg") is None and origin.day_in_name("PXL_19700215_1.jpg") == 45


def test_a_folder_of_an_earlier_year_tells_too():
    rows = {"file": ["a.jpg", "b.jpg"], "camera": [None] * 2, "filetime": [False] * 2, "folder_year": [1969, 1970], "when": [45 * DAY] * 2}
    assert origin.misdated(rows, np.array([45, 45])).tolist() == [True, False]


def test_a_picture_from_the_same_camera_model_cannot_move_somebody_impossibly_far():
    there = [(d, h, FAR, "IMG_1.HEIC", MINE) for d in (50, 51, 52) for h in (2, 5, 8)]
    p = library(*there, (51, 6, HOME, "IMG_7.HEIC", MINE))
    assert [p.rows["file"][i] for i in np.flatnonzero(p.guest == origin.ELSEWHERE)] == ["IMG_7.HEIC"]


def test_a_day_far_away_is_a_trip_without_a_night():
    near, out = (40.1, -100.0), (40.7, -100.0)
    flight = [(45, 2, near, "IMG_2.HEIC", MINE), (45, 3, out, "IMG_3.HEIC", MINE), (45, 4, near, "IMG_4.HEIC", MINE)]
    a, b, c = library(*flight), library((45, 2, near, "IMG_2.HEIC", MINE)), library((45, 8, near, "IMG_2.HEIC", MINE), (47, 3, near, "IMG_2.HEIC", MINE))
    assert own_trips(a)[0] == []
    trip, = day_trips({"a": a, "b": b, "c": c}, set())
    assert (trip.first, trip.last, set(trip.travellers), len(trip.photos)) == (45, 45, {"a", "b"}, 4), "c was at the same place at another hour"
    assert day_trips({"a": a}, {("a", 45)}) == [], "that day is of a longer trip"
    assert day_trips({"c": c}, set()) == [], "nobody went far"
    trip, = day_trips({"a": a, "c": c}, set(), {(frozenset("ac"), 45)})
    assert set(trip.travellers) == {"a", "c"}, "one is in the other's photo"
