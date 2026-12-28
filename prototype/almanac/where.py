"""Where the photos are, and who was where when. Everything here is only for looking: it is worked out from what is there now, for the one who
looks, and nothing of it is kept or sent."""
from __future__ import annotations

import time
from collections import Counter, defaultdict
from datetime import date
from uuid import UUID

import numpy as np

from almanac.moments import origin
from almanac.moments.timeline import km

FINE, KEPT = 2, 600     # decimals of a point on the map, about a kilometre; seconds until photos are counted again
SHOWN, STOP_KM = 120, 15  # photos at a time; closer than this is the same place
WAYS = ("kept", "scored", "trips", "placed", "camera", "out")  # what the overview can count
ASKED = {"kept": "SELECT asset_id FROM almanac.moment_asset WHERE left_out IS NULL AND behind IS NULL", "scored": "SELECT asset_id FROM almanac.photo_score WHERE draft IS NOT NULL",
         "trips": "SELECT DISTINCT a.asset_id FROM almanac.trip_asset a JOIN almanac.trip t ON t.id = a.trip_id WHERE t.status <> 'refused'",
         "out": "SELECT asset_id FROM almanac.moment_asset WHERE left_out IS NOT NULL"}


VIEWS = {"lines": True, "replay": True, "pairs": True, "places": True, "weeks": True, "facts": True, "rows": False}  # and whether it is shown until somebody chooses


TIES = ("rows", "grid")  # two rows of faces and trips, or who was where


def chosen(views: list[str] | None) -> list[str]:
    return [v for v, usual in VIEWS.items() if (usual if views is None else v in views)]


def pick(views) -> list[str] | None:
    """What somebody wants to see. None: the usual ones again."""
    if views is not None and not (isinstance(views, list) and all(v in VIEWS for v in views)):
        raise ValueError("unknown view")
    return views


class Library:
    """Every photo this person may open, as columns. Held back ones are not in it."""

    def __init__(self, pipe, user: UUID):
        rows = pipe.db.openable(user)
        self.id, owner, self.lat, self.lon, self.day, camera = (list(x) for x in zip(*rows)) if rows else ([],) * 6
        self.owners, self.n = sorted(set(owner)), {a: n for n, a in enumerate(self.id)}
        at = {o: n for n, o in enumerate(self.owners)}
        self.who = np.array([at[o] for o in owner], int)
        self.lat, self.lon = np.array(self.lat, float), np.array(self.lon, float)
        self.day, self.camera = np.array(self.day, int), np.array(camera, bool)
        self.year = (np.array(self.day, "datetime64[D]").astype("datetime64[Y]").astype(int) + 1970) if rows else np.array([], int)
        for k, q in ASKED.items():
            those = {a for a, in pipe.conn.execute(q)}
            setattr(self, k, np.array([a in those for a in self.id], bool))
        self.placed, self.at = ~np.isnan(self.lat), time.monotonic()

    def some(self, body: dict, only: set | None = None):
        """Which photos somebody asks for: of these people, years and kind, within a part of the map. only: and among these."""
        ok = ~self.out
        if only is not None:
            among = np.zeros(len(self.id), bool)
            among[[self.n[a] for a in only if a in self.n]] = True
            ok &= among
        if (who := body.get("people")) is not None:
            ok &= np.isin(self.who, [n for n, o in enumerate(self.owners) if str(o) in set(map(str, who))])
        for key, side in (("from", 1), ("to", -1)):
            if body.get(key):
                day = (date.fromisoformat(str(body[key])) - date(1970, 1, 1)).days
                ok &= side * self.day >= side * day
        if (kind := body.get("kind")) in WAYS:
            ok &= getattr(self, kind)
        if box := body.get("box"):
            west, south, east, north = (float(x) for x in box)
            inside = (self.lon >= west) & (self.lon <= east) if west <= east else (self.lon >= west) | (self.lon <= east)
            ok &= self.placed & inside & (self.lat >= south) & (self.lat <= north)
        return ok


def spots(lib: Library, body: dict, only: set | None = None) -> dict:
    """{"points": [[lat, lon, photos]]} for the map, photos of about one kilometre together."""
    n = Counter(zip(np.round(lib.lat[ok := (all_ := lib.some(body, only)) & lib.placed], FINE).tolist(), np.round(lib.lon[ok], FINE).tolist()))
    return {"points": [[a, b, k] for (a, b), k in n.items()], "photos": int(ok.sum()), "without": int((all_ & ~lib.placed).sum()),
            "people": [str(o) for o in lib.owners], "years": sorted({int(y) for y in lib.year[lib.placed & ~lib.out]})}


def photos(pipe, user: UUID, lib: Library, body: dict, only: set | None = None) -> dict:
    """Some photos of a place, person or year, the latest first."""
    if body.get("kind") == "out":
        raise ValueError("what was left out is under Held back")
    at = np.flatnonzero(lib.some(body, only))
    start = max(0, int(body.get("start") or 0))
    at = at[np.argsort(-lib.day[at], kind="stable")]
    some = [int(i) for i in at[start:start + SHOWN]]
    still = pipe.db.visible_to(user, [lib.id[i] for i in some])
    day = lambda i: (date(1970, 1, 1).toordinal() + int(lib.day[i]))
    return {"of": len(at), "next": start + SHOWN if start + SHOWN < len(at) else None,
            "photos": [{"id": str(lib.id[i]), "owner": str(lib.owners[lib.who[i]]), "day": date.fromordinal(day(i)).isoformat()} for i in some if lib.id[i] in still]}


COUNTED = 60  # seconds until the overview counts again
FATE = ("sent", "to_send", "repeat", "weak", "ordinary", "no_memory", "misdated", "private", "people", "archived", "later")  # what became of a photo: always one of these
FATES = """SELECT m.owner_id, to_char(m.starts_at, 'YYYY-MM'), CASE WHEN p.asset_id IS NOT NULL THEN 'sent' WHEN a.left_out IN ('maybe private','kept private') THEN 'private'
      WHEN a.left_out = %(lost)s THEN 'misdated' WHEN a.left_out IS NOT NULL THEN 'no_memory' WHEN a.asset_id = ANY(%(due)s) THEN 'to_send' WHEN a.behind IS NOT NULL OR o.why = 'alike' THEN 'repeat' WHEN o.why = 'people' THEN 'people' WHEN x.asset_id IS NOT NULL THEN 'weak' ELSE 'ordinary' END,
      count(*), count(*) FILTER (WHERE a.left_out IS NULL AND a.behind IS NULL), count(x.asset_id), count(a.left_out)
    FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id LEFT JOIN almanac.photo_score p ON p.asset_id = a.asset_id AND p.draft IS NOT NULL LEFT JOIN almanac.passed_over o ON o.asset_id = a.asset_id
      LEFT JOIN (SELECT DISTINCT x.asset_id FROM almanac.trip_asset x JOIN almanac.trip t ON t.id = x.trip_id WHERE t.status <> 'refused') x ON x.asset_id = a.asset_id GROUP BY 1, 2, 3"""


def counted(pipe, due: list[UUID]) -> dict[str, dict[str, dict[str, int]]]:
    """{person: {what: {month: photos}}} of the whole server, for the overview: numbers only. Every photo has one fate, and "all" is their sum. due: those a
    run would send. A photo that has the day its file was copied as its date counts in the year its name tells ("2011", without a month), or under ""."""
    out: dict = defaultdict(lambda: defaultdict(Counter))
    for owner, month, fate, n, kept, trips, left in pipe.conn.execute(FATES, {"lost": origin.MISDATED, "due": due}):
        x = out[str(owner)]
        for k, v in ((fate, n), ("kept", kept), ("trips", trips), ("out", left)):
            x[k][month] += v
        x["scored"][month] += n if fate == "sent" else 0
        x["done"][month] += n
    for owner, month, n, placed, camera in pipe.db.month_facts():
        x = out[str(owner)]
        x["all"][month], x["placed"][month], x["camera"][month] = n, placed, camera
    away = pipe.db.put_away()  # what somebody archived in Immich is left alone, so it never waits to be sorted
    known = {a for a, in pipe.conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE asset_id = ANY(%s)", ([a for _, _, a in away],))}
    for owner, month, asset in away:
        if asset not in known:
            out[str(owner)]["archived"][month] += 1
    for x in out.values():
        over = 0  # an occasion counts in the month it began, so a few of its photos may be of the next one
        for month in sorted({*x["all"], *x["done"]}):
            left = x["all"][month] - x["done"][month] - x["archived"][month] - over
            x["later"][month], over = max(0, left), max(0, -left)
        del x["done"]
    began = dict(pipe.conn.execute("SELECT a.asset_id, to_char(m.starts_at, 'YYYY-MM') FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.left_out=%s AND NOT EXISTS "
                             "(SELECT 1 FROM almanac.photo_score p WHERE p.asset_id = a.asset_id AND p.draft IS NOT NULL)", (origin.MISDATED,)).fetchall())
    for owner, had, file, folder, asset in pipe.db.file_months(list(began)):
        x, real = out[str(owner)], str(origin.real_year(file, folder) or "")
        for k in ("all", "misdated"):
            x[k][had if k == "all" else began[asset]] -= 1
            x[k][real] += 1
    return {o: {k: {m: n for m, n in v.items() if n > 0} for k, v in x.items()} for o, x in out.items()}


def _short(name: str) -> str:
    return (name.split() or [""])[0].casefold()


def journeys(pipe, user: UUID, trips: list[dict], names: dict[UUID, str]) -> dict:
    """The trips of one person's page, with who was there and the places in the order they were visited. Only what the page of each trip shows too,
    and places only from photos this person can open and that are not held back."""
    trips = [t for t in trips if t["parent"] is None and not t["beside"] and t["status"] != "refused" and not t["album"]]
    first = Counter(_short(n) for n in names.values() if n.strip())
    account = {_short(n): (str(u), n) for u, n in names.items() if n.strip() and first[_short(n)] == 1}
    ids: dict[str, list] = defaultdict(list)
    for t, a in pipe.conn.execute("SELECT trip_id, asset_id FROM almanac.trip_asset WHERE trip_id = ANY(%s)", ([t["id"] for t in trips],)):
        ids[t].append(a)
    every = list({a for v in ids.values() for a in v})
    out_ = {a for a, in pipe.conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE left_out IS NOT NULL AND asset_id = ANY(%s)", (every,))}
    where = {r[0]: r[1:] for r in pipe.db.whereabouts(list(pipe.db.visible_to(user, every) - out_))}
    got_it = dict(pipe.conn.execute("SELECT id, readers FROM almanac.trip WHERE id = ANY(%s)", ([t["id"] for t in trips],)).fetchall())  # recognised there too, see almanac.readers
    out, people, nameless = [], {}, []
    for t in trips:
        there = {}
        for m in t["members"]:
            there[m] = names.get(UUID(m), "")
        for n in t["people"]:
            who, name = account.get(_short(n), (n.casefold(), n))
            there.setdefault(who, name)
        for u in got_it.get(t["id"], ()) if str(user) in t["members"] else ():  # a guest gets no names the trip's page does not give
            there.setdefault(str(u), names.get(u, ""))
        people |= there
        stops = _stops(sorted((where[a] for a in ids[t["id"]] if a in where), key=lambda r: r[0]))
        nameless += [s for s in stops if not s["name"]]
        out.append({"id": t["id"], "title": t["title"], "first": t["first"], "last": t["last"], "people": sorted(there), "photos": t["photos"], "status": t["status"], "near": bool(t["near"]), "stops": stops})
    for s, town in zip(nameless, pipe.db.towns([(s["lat"], s["lon"]) for s in nameless])):
        s["name"] = town and f"near {town}"
    n = Counter(p for t in out for p in t["people"])
    return {"trips": out, "people": [{"id": p, "name": people[p], "trips": k} for p, k in sorted(n.items(), key=lambda x: (-x[1], people[x[0]]))]}


def _stops(rows: list[tuple]) -> list[dict]:
    """rows: (time, lat, lon, city, country) in order of time. A place somebody only passed with a photo or two joins the one before."""
    parts: list[list] = []
    for r in rows:
        if parts and float(km(np.array([r[1:3]], float), np.median([x[1:3] for x in parts[-1][-20:]], 0))[0]) <= STOP_KM:
            parts[-1].append(r)
        else:
            parts.append([r])
    whole = [p for p in parts if len(p) >= max(2, len(rows) // 200)] or parts
    out = []
    for p in whole:
        lat, lon = np.median([x[1:3] for x in p], 0)
        city = Counter((x[3], x[4]) for x in p if x[3]).most_common(1)
        if out and float(km(np.array([[lat, lon]]), np.array([out[-1]["lat"], out[-1]["lon"]]))[0]) <= STOP_KM:
            out[-1] |= {"last": p[-1][0].date().isoformat(), "photos": out[-1]["photos"] + len(p)}
            continue
        out.append({"lat": round(float(lat), 4), "lon": round(float(lon), 4), "name": city and ", ".join(filter(None, city[0][0])) or None, "country": city[0][0][1] if city else None,
                    "first": p[0][0].date().isoformat(), "last": p[-1][0].date().isoformat(), "photos": len(p)})
    return out
