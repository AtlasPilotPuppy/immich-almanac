"""Titles and descriptions for trips, from facts alone. Local: no model and no upload.

A place counts as visited only if photos were taken there; an activity counts only if it was seen in the photos;
a person counts only if the user named them in Immich. Names people gave their albums are not used, neither as a
source nor to score the result: they are inconsistent. A person can change every word before it is published.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

import numpy as np

from almanac import taxonomy
from almanac.moments.timeline import km
from almanac.places import AIRPORTS

RUNWAYS = {kind for kind, _ in AIRPORTS.values()} - {"former airfield", "large airport"}
AT_STRIP = 0.8  # km from the middle of a runway
FLYING = {f"air/{x}" for x in ("small_plane", "piloting", "bush_flying", "float_plane", "scenic_flight")}
AT_HOME = {"home", "celebration", "food", "holiday"}  # groups that make a trip a visit to people
NOT_NEWS = {"reference", "other", "travel"}           # never what a trip was about
AREAS = ("national park", "national monument", "national preserve", "national seashore", "national lakeshore",
         "national recreation area", "national park area", "island", "desert")
MINOR = {"resort", "campground", "former airfield", "stadium", "large airport", "airport", "mountain range"}
# Where the first words of the full text do not make a good short one.
SHORT = {"air/small_plane": "small planes", "air/piloting": "flying a small plane", "air/scenic_flight": "views from a small plane",
         "air/para_ground": "paragliding", "trail/scenic_view": "viewpoints", "trail/rv_camping": "van and cabin stays",
         "trail/wildlife": "wildlife", "trail/hiking": "hiking", "trail/stargazing": "night skies", "trail/camping": "camping",
         "mountain/rock_climbing": "rock climbing", "mountain/mountaineering": "mountaineering",
         "snow/resort_skiing": "resort skiing", "snow/snow_play": "playing in the snow",
         "sights/city": "exploring the city", "sights/worship": "temples and churches", "sights/national_park": "park visits",
         "sights/historic": "historic sites", "sights/monument": "landmarks", "sights/natural_wonder": "natural wonders",
         "sights/museum": "museums", "wheels/bike_packing": "bikepacking", "wheels/car_photo": "cars",
         "home/gathering": "time with family and friends", "home/kids_play": "children playing", "home/newborn": "the new baby",
         "home/pets": "pets", "home/portrait": "portraits", "food/restaurant": "eating out", "food/drinks": "coffee and drinks",
         "food/home_meal": "meals at home", "water/pool": "swimming", "sport/ball_play": "ball games",
         "home/games": "games", "home/crafts": "arts and crafts", "holiday/fireworks": "fireworks"}


def short(key, own=None):
    return SHORT.get(key) or taxonomy.names(own).get(key, key).split(":")[0].split(" or ")[0].split(",")[0]


CITIES = {"Delhi", "Berlin", "Hamburg", "Vienna", "Singapore", "Hong Kong", "Macau", "Beijing", "Shanghai", "Tokyo", "Seoul", "Chandigarh",
          "Mexico City", "Buenos Aires F.D.", "Bogota D.C.", "Brussels Capital", "Greater London", "Washington, D.C.", "Dubai"}  # regions that are one city


def facts(stops, activities=(), people=(), home=(), kind="trip", land=None, start=None):
    """stops: [(day, photos, city, state, country, [places], middle)], one per outing with a location.

    activities: [{ids}] seen in the photos, one set per moment that was looked at.
    people: names of companions, most often seen first. home: regions the travellers live in. start: the one they set out from.
    """
    days = {s[0] for s in stops}
    seen, regions, towns, countries = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(set)
    kinds, weight = {}, Counter()
    for day, photos, city, state, country, places, *_ in stops:
        for group, name in ((towns, state if state in CITIES else city), (regions, state), (countries, country)):
            if name:
                group[name].add(day)
        strips = sorted((p for p in places if p["kind"] in RUNWAYS), key=lambda p: p["km"])
        # Only the nearest strip, and only when standing at it: small fields often lie side by side.
        for p in [p for p in places if p["kind"] not in RUNWAYS] + [p for p in strips[:1] if p["km"] <= AT_STRIP]:
            if p["name"]:
                seen[p["name"]].add(day)
                kinds[p["name"]] = p["kind"]
                weight[p["name"]] += photos
    way = route(stops, home)
    if way and start and start != way[1] and not any(a in FLYING for here in activities for a in here):  # a plane starts where it is kept
        way = start, way[1]
    share = lambda group: sorted(((len(v) / len(days), k) for k, v in group.items()), reverse=True)
    strips = [n for n in seen if kinds[n] in RUNWAYS]
    sights = sorted((n for n in seen if kinds[n] not in MINOR | RUNWAYS and kinds[n] not in AREAS), key=lambda n: -weight[n])
    return {"days": len(days), "countries": share(countries), "kind": kind, "land": land, "regions": share(regions), "towns": share(towns),
            "route": way, "home": list(home),
            "areas": [(s, n) for s, n in share(seen) if kinds[n] in AREAS],
            "strips": strips, "sights": sights[:6], "kinds": kinds, "people": list(people),
            "activities": Counter(a for here in activities for a in here).most_common(), "looked_at": len(activities)}


def route(stops, home=()):
    """(first region, last region) of a journey that ended far from where it began. None for a loop or a return."""
    known = [s for s in stops if s[3]]
    if len(known) < 2 or known[0][3] == known[-1][3] or known[-1][3] in home:
        return None
    if len(known[0]) > 6:
        away = km(np.array(known[0][6]), np.array([s[6] for s in known]))
        if away[-1] < 0.6 * away.max():
            return None
    return known[0][3], known[-1][3]


def listed(names, last="and"):
    names = list(names)
    return f"{', '.join(names[:-1])} {last} {names[-1]}" if len(names) > 1 else "".join(names)


def seen_in(f, test):
    return sum(n for a, n in f["activities"] if test(a))


def title(f):
    """The smallest area that still covers the trip, or its route; who it was with, when it was a visit."""
    places, way = [n for s, n in f["areas"] if s >= 0.3][:2], None
    if f["kind"] == "journey" and f["countries"] and f["countries"][0][0] >= 0.7 and f["countries"][0][1] != f["land"]:
        return f["countries"][0][1]  # its chapters say where in the country
    if not places and f["towns"] and f["towns"][0][0] >= 0.6:
        places = [f["towns"][0][1]]
    if not places:
        # The way out and back crosses the home region: it says nothing about where the trip went.
        beyond = [(s, n) for s, n in f["regions"] if n not in f["home"]]
        if len(f["countries"]) > 1 and f["countries"][1][0] >= 0.2:
            level = f["countries"]
        elif f["regions"] and not beyond:
            level = [(1, n) for _, n in f["towns"][:2]] or f["regions"]
        else:
            level = beyond or f["countries"]
        places = [n for s, n in level if s >= 0.2][:3] or [n for _, n in level[:2]]
        # On the move: no region holds most of the days, or a stay of three.
        if f["route"] and len(f["regions"]) > 1 and f["regions"][0][0] < 0.6 and f["regions"][0][0] * f["days"] < 2.5:
            way = "{} to {}".format(*f["route"])
    name = listed(places) or "Trip"
    if f["looked_at"] and seen_in(f, FLYING.__contains__) * 2 >= f["looked_at"]:
        return f"Flying from {way}" if way else f"Flying in {name}"
    groups = {a.split("/")[0] for a, _ in f["activities"]}
    if f["people"] and groups & AT_HOME and seen_in(f, lambda a: a.split("/")[0] in AT_HOME) * 2 >= f["looked_at"]:
        return f"With {listed(f['people'][:3])} in {name}"
    return way or name


def near(why, people, f, names, placed=True):
    """Of a big moment at home: only what is certain, so not what it merely looks like. placed: whether any photo says where it was."""
    if why.get("birthday"):
        return f"{listed(n.title() for n in why['birthday'])}’s birthday"
    if why.get("kept"):
        return why["kept"]
    town = next((n for _, n in f["towns"]), None)
    if why.get("scans") or why.get("days", 0) > 1:
        return f"With {listed(people[:3])}" if people else "Old photographs" if why.get("scans") else "A few days in a row"
    return f"With {listed(people[:3])}" if people else f"A big day in {town}" if town else "A big day at home" if placed and not why.get("days") else "A big day"


def signs(why, names, guest=False) -> list[str]:
    """Why a day at home counts, in words. A guest is not told whose birthday it was."""
    out = [f"{listed(n.title() for n in why['birthday'])}’s birthday"] if why.get("birthday") and not guest else ["a birthday"] if why.get("birthday") else []
    out += [why["kept"]] if why.get("kept") else []
    out += ["old photographs that were scanned"] if why.get("scans") else []
    out += [f"{why['days']} days in a row with photos that look alike"] if why.get("days", 0) > 1 and not why.get("album") else []
    out += [f"looks like: {short(why['feast'])}"] if why.get("feast") else []
    out += [f"{why['company']} people"] if why.get("company") else []
    out += ["rare visitors"] if why.get("visitors") else []
    out += ["far more photos than usual"] if why.get("many") else []
    out += ["several of you took photos"] if why.get("both") else []
    return out + (["somebody made an album of it"] if why.get("album") else [])


def when(first, last):
    a, b = (date(1970, 1, 1) + timedelta(days=int(d)) for d in (first, last))
    if a == b:
        return f"{a.day} {a:%b %Y}"
    if a.year != b.year:
        return f"{a.day} {a:%b %Y} to {b.day} {b:%b %Y}"
    return f"{a.day} {a:%b} to {b.day} {b:%b %Y}" if a.month != b.month else f"{a.day}-{b.day} {b:%b %Y}"


def description(f, own=None):
    """Sentences for the album. Only what is certain: nearby sights are offered separately, to add by hand."""
    did = list(dict.fromkeys(short(a, own) for a, _ in f["activities"] if a.split("/")[0] not in NOT_NEWS))[:5]
    out = [listed(did)[:1].upper() + listed(did)[1:] + "."] if did else []
    if f["areas"]:
        out.append(f"In {listed(n for _, n in f['areas'][:4])}.")
    if f["towns"]:
        out.append(f"Around {listed(n for _, n in f['towns'][:4])}.")
    if f["strips"]:
        out.append(f"Airfields: {', '.join(f['strips'][:8])}.")
    if f["people"]:
        out.append(f"With {listed(f['people'][:6])}.")
    return " ".join(out)


def ideas(f):
    """Not certain enough to write down, worth offering: [(name, why)]"""
    return [(n, f"{f['kinds'][n]} nearby") for n in f["sights"]]


def companions(trip_days, faces, usual_days, usual, household=()):
    """Names seen on at least 40% of the trip's days, and at least three times as often as at other times.

    faces and usual: {(person, name): {days}} on the trip and outside any trip.
    """
    out = []
    for (person, name), days in faces.items():
        share = len(days) / max(1, trip_days)
        base = len(usual.get((person, name), ())) / max(1, usual_days)
        if person not in household and share >= 0.4 and share >= 3 * base:
            out.append((-share, name))
    return [name for _, name in sorted(out)]
