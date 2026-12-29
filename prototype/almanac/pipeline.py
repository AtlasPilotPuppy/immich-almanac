"""The stages from an Immich library to proposed albums. Each reads and writes the almanac schema, so any can be
run again or replaced alone. Nothing here calls a cloud model or writes to Immich: see almanac.worker."""
from __future__ import annotations

import ctypes
import gc
import hashlib
import json
import re
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import numpy as np
import psycopg
from psycopg.types.json import Jsonb

from almanac import choose, compose, detect, graph, groups, health, household, instance, known, late, lend, people, places, profile, readers, region, tagged, taxonomy
from almanac.config import Settings, cloud_allowed
from almanac.jobs import Queue
from almanac.context import seconds
from almanac.quality import ask, kinds, score
from almanac.similarity import frames, raw
from almanac.ledger import Ledger
from almanac.moments import chapters, describe, nearby, origin, segment, trips
from almanac.moments.trips import Photos
from almanac.publish import albums, stacks
from almanac.sheets import Files, Seen, keep, kept, sheet, write
from almanac.source.db import ImmichDB
from almanac.source.paths import map_path
from almanac.tagger import HOLD, LIKELY, PAPER_LABELS, Tagger

FEWEST = 10     # photos a trip needs to be worth an album
ASK = " Were you there? Add your own photos."  # in the album of a wider circle, where everybody is an editor
FEW = 20        # an album made by several people is worth splitting into trips only when a trip has this many photos
OFTEN = 21      # days in a year at one spot: probably somebody's home, so its coordinates stay here
ENOUGH = 4      # photos a moment needs to be worth looking at
SHEET = 12
DRAWERS = 10    # mostly waiting for the disks
EPOCH = date(1970, 1, 1)
SHOTS = 50  # stacked in one go
LOST = "no file"  # Immich knows the photo, but its picture is not on the disk
OUT_FOR_GOOD, SEEN_ON, KEPT, FINE = "Screenshots and documents", "A photo of a screen or of film", "Kept private", "Probably fine"

MEND = 300  # sheets that are drawn again at a time


def day(n: int) -> date:
    return EPOCH + timedelta(days=int(n))


def _render(job):
    """(name, hash) of a contact sheet written to disk, or None if a preview cannot be read."""
    name, folder, paths, columns = job
    try:
        return name, keep(folder, name, sheet(paths, columns, 256))
    except Exception:
        return None


def give_back() -> None:
    """Memory that is free again goes back to the server. By itself Python's C library keeps much of it for later."""
    gc.collect()
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError):  # another C library, which does as it likes
        pass


class Pipeline:
    def __init__(self, settings: Settings, db: ImmichDB, conn: psycopg.Connection, index=None):
        self.settings, self.db, self.conn = instance.over(settings, conn), db, conn
        db.called = lambda owner=None: people.names(conn, owner)
        db.tags = lambda: tagged.rows(conn)
        db.unsaid = lambda: known.unsaid(conn)
        db.lent, db.settle = lambda: lend.rows(conn, self.settings), lambda here, gone: lend.settle(conn, here, gone)
        self.sheets = settings.data_dir / "sheets"
        self.sheets.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.tagger = Tagger(settings.ml_url, settings.data_dir / "text-vectors")
        self._index, self._region, self._libraries, self.files = index, None, {}, Files()
        self._mine, self._gates, self._stamps, self.look_again = threading.local(), defaultdict(threading.RLock), {}, None
        self._used = time.monotonic()  # when somebody last needed a library

    between = None  # called with (done, of) while photos are measured. May raise ask.GiveWay

    def anew(self) -> Pipeline:
        """One that has read no library yet. What does not come from the databases stays: places, the words of the local model, which files there are."""
        out = Pipeline(self.settings, self.db, self.conn, self._index)
        out._region, out.tagger, out.files = self._region, self.tagger, self.files
        return out

    def rest(self, after: float) -> bool:
        """Let go of libraries and faces nobody needed for so many seconds. A hundred thousand photos take about 400 MB, and reading them again a few seconds."""
        at, faces = getattr(self, "looks", (0.0, None))
        if not self._libraries and faces is None or time.monotonic() - max(self._used, at) < after:
            return False
        self._libraries.clear()  # who is working with one still has it
        self.looks = 0.0, None
        give_back()
        return True

    # Of whoever is asking now: several people use the page at once.
    @property
    def work(self) -> int | None:
        """The run that jobs laid out from here belong to."""
        return getattr(self._mine, "work", None)

    @work.setter
    def work(self, run: int | None) -> None:
        self._mine.work = run

    @property
    def payer(self) -> UUID | None:
        """Else whose credits they use: who is on the page now."""
        return getattr(self._mine, "payer", None)

    @payer.setter
    def payer(self, user: UUID | None) -> None:
        self._mine.payer = user

    @property
    def region(self):
        """What is known about countries, or None if it was not downloaded."""
        if self._region is None and self.settings.places_dir:
            self._region = region.load(self.settings.places_dir)
        return self._region

    @property
    def index(self):
        if self._index is None:
            self._index = places.load(self.settings.places_dir) if self.settings.places_dir else places.Index([], [])
        return self._index

    # --- who ------------------------------------------------------------------------------------------------

    def groups(self) -> list[groups.Group]:
        return groups.find(self.db.owners(), self.db.partners(), self.db.albums(),
                           self.settings.share_partners, self.settings.share_albums)

    def groups_of(self, user: UUID, every: list | None = None) -> list[groups.Group]:
        """Theirs, and the trips a partner took alone: with sharing both ways, this person sees those photos in Immich already."""
        circle = self.pool_members(user)
        return [g for g in (self.groups() if every is None else every) if user in g.members or g.source == "own" and g.members[0] in circle]

    # Trips of those groups. Takes the user and their circle.
    THEIRS = "(%s = ANY(t.members) OR t.source = 'own' AND t.members <@ %s)"

    def own(self, members) -> tuple[dict, list[str], list]:
        """Added names, hobbies and profiles of everyone in a group, together."""
        people = [profile.load(self.conn, m) for m in members]
        return (taxonomy.merge([p.own for p in people]), [h for p in people for h in p.hobbies],
                people)

    def _pools(self) -> list[groups.Group]:
        """Only those who share whole libraries. Reading all albums for that would take most of the time a picture needs."""
        return [g for g in groups.find(self.db.owners(), self.db.partners(), [], self.settings.share_partners, False) if g.source == "partners"]

    def pool_members(self, owner: UUID) -> tuple[UUID, ...]:
        """The person and everyone they form one library with. Two of these partners need not share with each other, so this
        only tells which trips the person took alone. What a group sees comes from its own members."""
        return tuple(sorted({owner}.union(*(g.members for g in self._pools() if owner in g.members))))

    def word_givers(self, owner: UUID) -> set[UUID]:
        """Whose added tags may describe this person's photos: only those in every partner group of theirs, because each
        of these groups reads the answers."""
        shared = [set(g.members) for g in self._pools() if owner in g.members]
        return {owner} | (set.intersection(*shared) if shared else set())

    def words(self, owner: UUID) -> dict:
        """The added tags that may be put on this person's photos, and so be sent and read by everyone who shares them."""
        return self.own([m for m in sorted(self.word_givers(owner)) if m == owner or self.cloud_allowed(m)])[0]

    def deciders(self, group: groups.Group) -> tuple[UUID, ...]:
        """Whose photos decide which trips this group had."""
        return self.pool_members(group.members[0]) if group.source == "own" else group.contributors

    # --- photos and moments ---------------------------------------------------------------------------------

    def library(self, owner: UUID, vectors: bool = True) -> Photos:
        self._used = time.monotonic()
        p = self._libraries.get(owner)
        if p is None or vectors and p.vecs is None:
            with self._gates[owner]:  # two who need it at once wait for the same one
                p = self._libraries.get(owner)
                if p is None or vectors and p.vecs is None:
                    self._stamps[owner] = time.monotonic(), self._stamp(owner)
                    p = self._libraries[owner] = self._load(owner, vectors)
        elif self.look_again and time.monotonic() - self._stamps[owner][0] > self.look_again:
            self._renew(owner)
        return p

    def _stamp(self, owner: UUID) -> tuple:
        """Changes when this library does, or was sorted again."""
        return self.db.stamp(owner), self.conn.execute("SELECT at FROM almanac.watched WHERE user_id=%s", (owner,)).fetchone()

    def _renew(self, owner: UUID) -> None:
        """Read a library again if it has changed. Nobody waits for it: until it is there, the page works with the one it has."""
        if not self._gates[owner].acquire(blocking=False):
            return
        try:
            old, self._stamps[owner] = self._stamps[owner][1], (time.monotonic(), self._stamp(owner))
        finally:
            self._gates[owner].release()
        if old != self._stamps[owner][1]:
            def read():
                with self.conn.turn(), self.db.conn.turn(), self._gates[owner]:
                    if (p := self._libraries.get(owner)) is not None:
                        self._libraries[owner] = self._load(owner, p.vecs is not None)
            threading.Thread(target=read, daemon=True).start()

    def _load(self, owner: UUID, vectors: bool) -> Photos:
        since = self.settings.date_floor
        p = Photos.of(self.db.library(owner, since), self.db.vectors(owner, since) if vectors else ())
        p.guests = np.isin(np.array(p.rows["id"], object), list(late.guests(self.conn, owner)))
        if p.guests.any():  # somebody else's photos say nothing about where this person was
            p.own_place = p.own_place.copy()
            p.own_place[p.guests] = np.nan
        origin.sort_out(p)
        if p.guests.any():  # but a guest put them into this very album, so they are of the trip however their file is named
            p.guest[p.guests & np.isin(p.guest, (origin.UNPLACED, origin.ELSEWHERE))] = None
        p.marks = self._marks(owner)
        rows = self.conn.execute("SELECT asset_id, left_out, behind, print FROM almanac.moment_asset JOIN almanac.moment m ON m.id = moment_id "
                                 "WHERE m.owner_id=%s AND (left_out IS NOT NULL OR behind IS NOT NULL OR print)", (owner,)).fetchall()
        p.left_out = {str(a): why for a, why, _, _ in rows if why is not None}
        p.behind = {str(a): str(b) for a, _, b, _ in rows if b is not None}
        p.prints = {str(a) for a, *_, old in rows if old}
        p.held = self.held_shots(owner, p)
        return p

    def _marks(self, owner: UUID) -> dict[str, dict]:
        """What people said of this person's photos, as it counts wherever they are used: the kind, the light, which frame stands for a picture.
        The owner's word comes first, then the last one. What others want in or out of an album counts only on their common trips: choose.words."""
        out, top = {}, {}
        for a, said, own, picture in self.conn.execute(
                "SELECT p.asset_id::text, p.said, p.said_by = m.owner_id, COALESCE(a.behind, a.asset_id) FROM almanac.photo_mark p JOIN almanac.moment_asset a ON a.asset_id = p.asset_id "
                "JOIN almanac.moment m ON m.id = a.moment_id WHERE m.owner_id=%s ORDER BY 3, p.said_at, p.asset_id", (owner,)):
            out[a] = out.get(a, {}) | {k: v for k, v in said.items() if k != "top" and (own or k != "keep")}
            if said.get("top"):
                top[picture] = a
        for a in top.values():
            out[a]["top"] = True
        return {a: said for a, said in out.items() if said}

    def reread_marks(self, owner: UUID) -> None:
        if p := self._libraries.get(owner):
            p.marks, p._shots, p._finished = self._marks(owner), None, None

    def held_shots(self, owner: UUID, p: Photos | None = None) -> set[str]:
        """Both versions of every shot saved as RAW and JPEG of which one is held back. Read afresh: a person may just have said so."""
        private = {str(a): why for a, why in self.conn.execute("SELECT asset_id, left_out FROM almanac.moment_asset JOIN almanac.moment m ON m.id = moment_id "
                                                               "WHERE m.owner_id=%s AND left_out IN ('maybe private','kept private','screenshot','document')", (owner,))}
        fine = {str(a) for a, in self.conn.execute("SELECT asset_id FROM almanac.reviewed_asset WHERE owner_id=%s AND fine", (owner,))}
        return raw.held((self.library(owner, vectors=False) if p is None else p).shots(), private, fine)

    def _lost(self, p) -> set[str]:
        """Photos without a picture that can be opened. They are in no album and on no sheet until Immich has made one again."""
        there = self.files.readable([x and map_path(x, self.settings.path_map) for x in p.rows["preview"]])
        if len(there) >= 20 and not any(there):  # else everything would be taken out, with what people said of it
            raise OSError("none of Immich's small pictures can be opened: is its folder there, and may this program read it?")
        return {a for a, ok in zip(p.rows["id"], there) if not ok}

    def _frames(self, owner: UUID, p, shown: list[int]) -> dict[str, str]:
        """{frame: the better frame of the same picture}, RAW files included. Only pictures with several frames are measured, each once."""
        ids, stacks = p.rows["id"], frames.stacked(p, shown)
        many = [s for s in stacks if len(s) > 1]
        flat = [i for s in many for i in s]
        if flat:
            said = ask.measured(self, [ids[i] for i in flat])
            faces, shutter = self.db.face_counts(owner), self.db.shutters(owner, self.settings.date_floor)
            kind = dict(zip(flat, kinds(p.vecs[flat], self.tagger.text, np.array([faces.get(ids[i], 0) for i in flat]),
                                        np.array([seconds(shutter.get(ids[i])) or np.nan for i in flat], float))[0]))
            kind |= {i: p.marks[ids[i]]["kind"] for i in flat if "kind" in p.marks.get(ids[i], {})}
            rank = p.rank()
            many = [frames.best_first(s, rank, kind[s[0]], [said.get(ids[i]) for i in s]) for s in many]
        behind = {ids[i]: ids[s[0]] for s in many for i in s[1:]}
        top = {ids[i] for i in shown}
        return behind | {r: behind.get(f, f) for r, finished in p.finished().items() if r in top for f in finished[:1] if f in top}

    def build_moments(self, owner: UUID) -> int:
        p = self.library(owner)
        if not len(p):
            return 0
        if p.vecs is None:
            p.vecs = np.zeros((len(p), 512), np.float32)
        r, ids = p.rows, p.rows["id"]
        private, looks, score = self.tagger.private(p.vecs)
        private, papery = np.array(private, bool), np.array([bool(x) and k in PAPER_LABELS and n > HOLD for x, k, n in zip(private, looks, score)], bool)
        if len(some := np.flatnonzero(private)):
            looks, score = list(looks), np.array(score, float)
            called, score[some], still = self.tagger.closer(p.vecs[some])
            for i, k in zip(some, called):
                looks[i] = k
            if self.settings.private_filter == "balanced":
                private[some] = still
        # Medical care the local filter missed and a model then named.
        ill = {str(a) for m, photos in self.conn.execute("SELECT a.answer, a.photos FROM almanac.answer a JOIN almanac.moment m ON m.id = a.moment_id "
                                                         "WHERE m.owner_id=%s AND a.answer ? 'seen'", (owner,)) if detect.medical({"x": m}) for a in photos or ()}
        with self.conn.cursor() as cur:
            cur.executemany("INSERT INTO almanac.held_asset VALUES (%s,%s,'Wound or medical') ON CONFLICT DO NOTHING", [(a, owner) for a in sorted(ill)])
        ill = dict(self.conn.execute("SELECT asset_id::text, why FROM almanac.held_asset WHERE owner_id=%s", (owner,)).fetchall())
        for i in [i for i, a in enumerate(ids) if a in ill]:
            private[i], looks[i], score[i] = True, ill[ids[i]], 1.0
        said = dict(self.conn.execute("SELECT asset_id::text, fine FROM almanac.reviewed_asset WHERE owner_id=%s", (owner,)).fetchall())
        private = np.array([not said.get(i, not held) for i, held in zip(ids, private)], bool)
        # The other version of a shot that is held back is too. A "no" to one always counts for all; a mere "maybe" does not undo
        # what a person said, or a set with it that they looked at and allowed.
        looked = {str(a) for a, in self.conn.execute("SELECT a.asset_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE m.owner_id=%s "
                                                     "AND m.upload='allowed' AND m.allowed_sha = m.sheet_sha AND a.left_out IS NULL", (owner,))}
        at, shots = {a: i for i, a in enumerate(ids)}, p.shots()
        for s in shots:
            no = any(said.get(a) is False for a in s)
            first = next((at[a] for a in s if private[at[a]]), None)
            if no or first is not None and not any(said.get(a) for a in s):
                for a in s:
                    if no and said.get(a) is not False:
                        said[a], private[at[a]] = False, True
                    elif not private[at[a]] and a not in looked:
                        private[at[a]], looks[at[a]], score[at[a]], papery[at[a]] = True, looks[first], score[first], papery[first]
        cell = lambda spot: tuple(np.round(spot / 0.005).astype(int))
        days = defaultdict(set)
        for i in np.flatnonzero(~np.isnan(p.every_place[:, 0])):  # a home counts as one whoever's camera saw it
            d = day(p.day[i])
            days[cell(p.every_place[i])].add(d)
        often = set()
        for c, seen in days.items():
            years = [d.year for d in seen]
            if max(years.count(y) for y in set(years)) >= OFTEN:
                often.add(c)
        agreed = [m for m in self.word_givers(owner) if m == owner or self.cloud_allowed(m)]  # these words may be sent
        album = origin.scans(r)[1]  # the family's old album, scanned and dated by hand: memories like any others
        # Screenshots and documents are never memories, unless a person said this one is.
        text = self.db.text_lengths(owner, self.settings.date_floor)
        named = np.array([segment.stray(f, True, True) == "screenshot" for f in r["file"]], bool)
        kind, sure = self.tagger.not_a_memory(p.vecs, np.array([text.get(i, 0) for i in ids]), np.array([bool(m) for m in r["make"]]))
        never = {i: "screenshot" if named[i] else kind[i] or "document" for i in range(len(p)) if said.get(ids[i]) is None
                 and (named[i] or kind[i] or papery[i])}
        sure = np.where(named, 1.0, sure)
        paper = {}  # the other version of a paper is one too. Left out after the moments are cut, so that these stay the same
        for s in shots:
            first = next((at[a] for a in s if at[a] in never), None)
            for a in s if first is not None and not any(a in said for a in s) else ():
                if at[a] not in never and a not in looked:
                    paper[at[a]], sure[at[a]] = never[first], sure[first]
        # So is a photo of a screen or of film, also in a set somebody allowed: whoever wants one says so under "Held back".
        showing, how = self.tagger.showing(p.vecs, np.asarray(p.when, float))
        seen_on = {i: SEEN_ON for i in map(int, np.flatnonzero(showing)) if i not in never and i not in paper and not private[i] and ids[i] not in said}
        for i in seen_on:
            paper[i], sure[i] = "document", how[i]
        never |= {int(i): origin.ELSEWHERE for i in np.flatnonzero(p.guest == origin.ELSEWHERE) if i not in never}
        never |= {int(i): p.guest[i] for i in np.flatnonzero(np.isin(p.guest, (origin.SCANNED, origin.MISDATED)))}
        names = {k: v for k, v in taxonomy.names(self.own(agreed)[0]).items() if k != "other/other"}
        # One frame stands for a picture from here on: for what is worth a look, on contact sheets, in albums and as key pictures.
        gone = self._lost(p)
        lost = {i for i in range(len(p)) if ids[i] in gone and i not in never and i not in paper and not private[i]}
        p.behind = self._frames(owner, p, [i for i in range(len(p)) if i not in never and i not in paper and i not in lost and not private[i]])
        # A small one with a sheet can be allowed on the page, so whoever labels it or writes about it needs its place and time too.
        drawn = {m for m, in self.conn.execute("SELECT id FROM almanac.moment WHERE owner_id=%s AND sheet_sha IS NOT NULL", (owner,))}
        written = {m for m, in self.conn.execute("SELECT DISTINCT unnest(c.moments) FROM almanac.caption c WHERE EXISTS (SELECT 1 FROM almanac.caption_text x WHERE x.caption_id = c.id)")}
        rows, assets, found, nowhere = [], [], {}, []
        known = [(f, m or old and "scanner") for f, m, old in zip(r["file"], r["make"], album)]
        sets = segment.moments(p.when, p.vecs, known, never) if p.guests is None or not p.guests.any() else [
            # What guests added is kept apart, so that the sheets, labels and texts of the owner's own occasions stay as they are.
            ([int(some[i]) for i in photos], {int(some[i]): why for i, why in odd.items()}) for some in (np.flatnonzero(~p.guests), np.flatnonzero(p.guests))
            for photos, odd in segment.moments(p.when[some], p.vecs[some], [known[i] for i in some], {n: never[i] for n, i in enumerate(some) if i in never})]
        for photos, odd in sets:
            left = {ids[i]: why for i, why in odd.items()} | {ids[i]: "kept private" if ids[i] in said else "maybe private" for i in photos if private[i]}
            left |= {ids[i]: paper[i] for i in photos if i in paper} | {ids[i]: LOST for i in photos if i in lost}
            found.update(left)
            good = [i for i in photos if not private[i] and i not in paper and i not in lost]
            span = photos or sorted(odd)
            mid = hashlib.sha256(f"{owner}|{ids[span[0]]}".encode()).hexdigest()[:16]
            t0, t1 = p.when[span[0]], p.when[span[-1]]
            pictures = sum(ids[i] not in p.behind for i in good)
            context = {"photos": len(good), "pictures": pictures}
            if len(good) >= ENOUGH or good and mid in drawn:
                start = datetime.fromtimestamp(t0, timezone.utc)
                spots = p.place[good][~np.isnan(p.place[good, 0])]
                spot = np.median(spots, 0) if len(spots) else None
                hidden = spot is not None and any((cell(spot)[0] + a, cell(spot)[1] + b) in often for a in (-1, 0, 1) for b in (-1, 0, 1))
                context |= {
                    "taken": f"Taken: {start:%A}, {start:%B}, from {start:%H}:00, over {(t1 - t0) / 60:.0f} minutes; {pictures} photos.",
                    "towns": sorted({", ".join(filter(None, (r["city"][i], r["country"][i]))) for i in good} - {""})[:3],
                    "tags": self.tagger.tags(segment.unit(p.vecs[good].mean(0)), names),
                    "places": self.index.near(*spot) if spot is not None and not hidden else [],
                    "spot": None if spot is None or hidden else [round(float(x), 2) for x in spot]}
                lands = Counter(r["country"][i] for i in good if r["country"][i])
                if lands and self.region:
                    land = lands.most_common(1)[0][0]
                    context["region"] = self.region.words(land, self.tagger.meal(p.vecs[good]))
                    if days := self.region.kept(land, start.date(), start.hour, context["tags"], names):
                        context["days"] = days
                if spot is not None and not hidden and not context["towns"] and mid not in written:
                    nowhere.append((context, spot, lands.most_common(1)[0][0] if lands else None))
            stamp = lambda t: datetime.fromtimestamp(t, timezone.utc)
            rows.append([mid, owner, stamp(t0), stamp(t1), context])
            assets += [(mid, ids[i], n, left.get(ids[i]), *((seen_on.get(i), float(sure[i])) if i in never or i in paper else (looks[i], float(score[i])) if private[i] else (None, None))) for n, i in enumerate(sorted([*photos, *odd]))]
        # Immich names a place only close to a town. Texts that are written already stay as they are: a new fact would have them written again.
        for (context, _, land), town in zip(nowhere, self.db.towns([spot for _, spot, _ in nowhere])):
            if town:
                context["towns"] = [", ".join(filter(None, (f"near {town}", land)))]
        rows = [(*r[:4], Jsonb(r[4])) for r in rows]
        p.left_out = found
        p.prints = {ids[i] for i in np.flatnonzero(self.tagger.prints(p.vecs) & ~album)}  # a scan with its own date is the picture, not a photo of one
        assets = [(*row, row[1] in p.prints, p.behind.get(row[1])) for row in assets]
        counted = defaultdict(set)
        for mid, asset, _, left, *_ in assets:
            if not left:
                counted[mid].add(asset)
        with self.conn.transaction():
            before = {m: set(ids) for m, ids in self.conn.execute(
                "SELECT m.id, array_agg(a.asset_id::text) FROM almanac.moment m JOIN almanac.moment_asset a ON a.moment_id = m.id "
                "WHERE m.owner_id=%s AND a.left_out IS NULL GROUP BY 1", (owner,))}
            gone = [r[0] for r in self.conn.execute("SELECT id FROM almanac.moment WHERE owner_id=%s", (owner,))]
            gone = list(set(gone) - {r[0] for r in rows})
            # Answers follow their photos: a moment gets a new id when its first photo changes.
            answered = self.conn.execute("SELECT moment_id, source, answer, created_at, photos, tiles, work_id FROM almanac.answer WHERE moment_id = ANY(%s)", (gone,)).fetchall()
            now_in = {a: m for m, photos in counted.items() for a in photos}
            # Most of a library is as it was, and only what is not is written: else each look would replace every row.
            was = {(m, a): (at, (n, why, look, printed, top)) for m, a, n, why, look, at, printed, top in self.conn.execute(
                "SELECT a.moment_id, a.asset_id::text, a.position, a.left_out, a.why, a.score, a.print, a.behind::text FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE m.owner_id=%s", (owner,))}
            # Scores come out a hair different each time. Within that they are the same: rounded, those at a border would be written at each sort.
            alike = lambda a, b: a is b or None not in (a, b) and abs(a - b) < 1e-4
            differ = [row for row in assets if not ((old := was.get(row[:2])) and old[1] == (*row[2:5], bool(row[6]), row[7]) and alike(old[0], row[5]))]
            old_rows = [*(was.keys() - {row[:2] for row in assets}), *(row[:2] for row in differ if row[:2] in was)]
            there = {m: (end, context) for m, end, context in self.conn.execute("SELECT id, ends_at, context FROM almanac.moment WHERE owner_id=%s", (owner,))}
            sets_ = [r for r in rows if there.get(r[0]) != (r[3], json.loads(json.dumps(r[4].obj)))]
            self.conn.execute("DELETE FROM almanac.moment WHERE id = ANY(%s)", (gone,))
            with self.conn.cursor() as cur:
                cur.executemany("INSERT INTO almanac.moment (id, owner_id, starts_at, ends_at, context) VALUES (%s,%s,%s,%s,%s) "
                                "ON CONFLICT (id) DO UPDATE SET ends_at=excluded.ends_at, context=excluded.context", sets_)
                for old, source, answer, at, photos, tiles, run in answered:
                    new, n = Counter(now_in[a] for a in before.get(old, ()) if a in now_in).most_common(1)[0] if before.get(old, set()) & now_in.keys() else (None, 0)
                    if n * 2 > len(before.get(old, ())):
                        cur.execute("INSERT INTO almanac.answer (moment_id, source, answer, created_at, photos, tiles, work_id) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                                    (new, source, Jsonb(answer), at, photos, tiles, run))
                cur.execute("DELETE FROM almanac.moment_asset WHERE (moment_id, asset_id) IN (SELECT * FROM unnest(%s::text[], %s::uuid[]))", ([m for m, _ in old_rows], [a for _, a in old_rows]))
                with cur.copy("COPY almanac.moment_asset (moment_id, asset_id, position, left_out, why, score, print, behind) FROM STDIN") as copy:
                    for row in differ:
                        copy.write_row(row)
            # Other photos than before: the old sheet and the go-ahead for it no longer count.
            still = counted.keys() | {r[0] for r in rows}
            changed = [m for m, ids in before.items() if m in still and counted[m] != ids]
            self.conn.execute("UPDATE almanac.moment SET sheet_sha=NULL, allowed_sha=NULL, upload='waiting' WHERE id = ANY(%s)", (changed,))
            self._void(changed)
            # Kept here once, kept here always: in whatever moment the photo is now.
            self.conn.execute("UPDATE almanac.moment SET upload='refused', allowed_sha=NULL WHERE owner_id=%s AND (upload <> 'refused' OR allowed_sha IS NOT NULL) AND id IN (SELECT moment_id "
                              "FROM almanac.moment_asset JOIN almanac.refused_asset USING (asset_id) WHERE left_out IS NULL)", (owner,))
        p.held = self.held_shots(owner)
        return len(rows)

    def _void(self, moments: list[str]) -> None:
        """Captions laid out from these sets wait until they are laid out anew. The hash of the sheet is not enough: a sheet shows
        a sample of a large set, and can come out the same without a photo that the caption tells of."""
        if moments:
            self.conn.execute("UPDATE almanac.caption SET sheets = sheets || (SELECT jsonb_object_agg(k, ''::text) FROM unnest(%s::text[]) k WHERE sheets ? k) WHERE sheets ?| %s::text[]", (moments, moments))

    # --- trips ----------------------------------------------------------------------------------------------

    def own_albums(self) -> set[UUID]:
        """Those Almanac made in Immich."""
        return {x for x, in self.conn.execute("SELECT (target->>'album_id')::uuid FROM almanac.change WHERE target ? 'album_id' UNION SELECT album_id FROM almanac.lent WHERE album_id IS NOT NULL UNION SELECT id FROM almanac.lent "
                                               "UNION SELECT inbox_id FROM almanac.guest_link WHERE inbox_id IS NOT NULL")}

    def named_albums(self, members, also=frozenset()) -> list[tuple[UUID, str, set[str]]]:
        """(album, name, photos) of the albums that people made themselves and that all of these can see. also: those one of them linked."""
        ours = self.own_albums()
        some = [(a, name) for a, name, who, _ in self.db.albums() if a not in ours and (a in also or set(members) <= set(who))]
        photos = self.db.photos_in([a for a, _ in some])
        return [(a, name, photos[a]) for a, name in some]

    def _others(self, group: groups.Group) -> Photos | None:
        people = {*group.contributors, *self.deciders(group)}
        rows = [r for r in self.db.album_photos(list(group.shared_albums), self.settings.date_floor)
                if UUID(r[1]) not in people] if group.shared_albums else []
        if not rows:
            return None
        p = Photos.of(rows)
        p.guest = np.full(len(p), None, object)
        p.guest[origin.misdated(p.rows, p.day)] = origin.MISDATED
        undated, dated = origin.scans(p.rows)
        p.guest[dated], p.guest[undated] = None, origin.SCANNED
        p.left_out = {i: "screenshot" for i, f in zip(p.rows["id"], p.rows["file"]) if segment.stray(f, True, True) == "screenshot"} | dict.fromkeys(self._lost(p), LOST)
        # What was held back in their own library is held back here too: it could neither be shown nor sent.
        p.left_out |= dict(self.conn.execute("SELECT asset_id::text, left_out FROM almanac.moment_asset WHERE left_out IS NOT NULL AND asset_id = ANY(%s::uuid[])", (list(p.rows["id"]),)))
        p.place = p.own_place  # several people's photos: a neighbour in time may have been elsewhere
        return p

    def pool(self, group: groups.Group):
        """(libraries, others): everyone whose photos decide which trips there were."""
        # An album's photos were chosen by people and are already shared, so nothing needs comparing or filtering.
        people = self.deciders(group)
        libraries = {o: self.library(o, vectors=not group.pool) for o in people}
        others = self._others(group)
        if group.pool:  # days, places and people come from the shared photos alone, not from what else somebody took
            only = set().union(*self.db.photos_in(group.pool).values())
            libraries = {o: p.within(only) for o, p in libraries.items()}
        return libraries, others

    def met(self, libraries) -> set:
        """{(two owners, day)}: one took a photo of the other, away from a home of both. By the names the owner of the photo gave: whom somebody else
        joined with whom must not put two people's photos together."""
        users, out = self.db.user_names(), set()
        first = {o: (users.get(o, "").split() or [""])[0].casefold() for o in libraries}
        for o, p in libraries.items():
            at = {i: n for n, i in enumerate(p.rows["id"])}
            for asset, _, name in people.own_faces(self, o, self.settings.date_floor) if len(libraries) > 1 else ():
                n = at.get(asset)
                if n is None or not p.counts(n) or np.isnan(p.place[n, 0]):
                    continue
                for other in libraries:
                    if other != o and first[other] and name.split()[:1] and name.split()[0].casefold() == first[other]:
                        d, spot = int(p.day[n]), p.place[n][None]
                        if not (trips.at_home(p, spot, d)[0] and trips.at_home(libraries[other], spot, d)[0]):
                            out.add((frozenset((o, other)), d))
        return out

    def near_home(self, group: groups.Group, libraries: dict, taken: set, used: set) -> list:
        """Big moments that were no trip, and what belongs together where no place is known, see almanac.moments.nearby."""
        if not self.settings.near:
            return []
        names, looks, chores, owners = defaultdict(set), {}, set(), list(libraries)
        for o in owners:
            for a, _, n in self.db.named_faces(o, self.settings.date_floor):
                if n.split():
                    names[a].add(n.split()[0].casefold())
        big = {t: k for k, t in taxonomy.names({}).items() if k.split("/")[0] in ("celebration", "show")}
        dull = {t for k, t in taxonomy.names({}).items() if k in ("home/diy", "home/gardening") or k.startswith("reference/")}
        for a, tags, days in self.conn.execute("SELECT a.asset_id::text, m.context->>'tags', m.context->'days' FROM almanac.moment m JOIN almanac.moment_asset a ON a.moment_id = m.id "
                                               "WHERE m.owner_id = ANY(%s) AND a.left_out IS NULL AND (m.context ? 'tags' OR m.context ? 'days')", (owners,)):
            first = re.match(r"(.+?) \d\.\d\d(?:,|$)", tags or "")
            if first and first[1] in dull:
                chores.add(a)
            looks[a] = big.get(first[1]) if first else None, next((d["name"] for d in days or () if d["likely"]), None)
        birthdays = defaultdict(set)
        for n, d in self.db.birthdays(owners):
            birthdays[d.month, d.day].add(n.split()[0].casefold())
        albums = [(n, ids) for _, n, ids in self.named_albums(group.members)]
        some = nearby.gathered(libraries, taken, used, albums, chores)
        used = used | {libraries[o].rows["id"][i] for t in some for o, i in t.photos}
        return some + nearby.find(libraries, taken, 4 - self.settings.near, names, looks, birthdays, albums, chores, used)

    def build_trips(self, group: groups.Group) -> int:
        libraries, others = self.pool(group)
        inside = list(self.db.photos_in(group.pool).values())
        only = set().union(*inside) if group.pool else None
        found = trips.together(libraries, others)
        if not group.pool:  # a trip belongs to those who were on it
            met = self.met(libraries)
            days_of = lambda some: {(o, int(libraries[o].day[i])) for t in some for o, i in t.photos if o in libraries}
            out = trips.day_trips(libraries, taken := days_of(found), met, others)
            found = [t for t in trips.there(found, libraries, met, others) + out + self.near_home(group, libraries, taken | days_of(out), {libraries[o].rows["id"][i] for t in found + out for o, i in t.photos if o in libraries})
                     if set(t.travellers) <= set(group.members) and (len(t.travellers) == 1) == (len(group.members) == 1)]
            libraries = {o: p for o, p in libraries.items() if o in group.contributors}
        lib = lambda o: libraries.get(o, others)
        moment_of = {}
        for o in group.contributors:
            moment_of.update({str(a): m for a, m in self.conn.execute(
                "SELECT asset_id, moment_id FROM almanac.moment_asset JOIN almanac.moment m ON m.id = moment_id "
                "WHERE m.owner_id=%s AND left_out IS NULL", (o,))})
        # What somebody else put into a shared album of these people is of the trip too: labelled and written about like their own.
        if self.settings.send_shared and others is not None and not group.pool:
            theirs = set(others.rows["id"])
            for m, assets, tiles in self.conn.execute("SELECT m.id, array_agg(a.asset_id::text), m.tiles::text[] FROM almanac.moment m JOIN almanac.moment_asset a ON a.moment_id = m.id AND a.left_out IS NULL "
                                                      "WHERE m.id IN (SELECT moment_id FROM almanac.moment_asset WHERE asset_id = ANY(%s::uuid[])) GROUP BY m.id", (sorted(theirs),)):
                if tiles is None or set(tiles) <= theirs:  # a sheet with more on it than they shared is not for the others
                    moment_of.update(dict.fromkeys(theirs & set(assets), m))
        whole = defaultdict(set)
        for a, m in moment_of.items():
            whole[m].add(a)
        away = set()
        for o, p in libraries.items():
            away |= {(o, d) for a, b in trips.own_trips(p)[0] for d in range(a, b + 1)}
        usual, usual_days, names_on = defaultdict(set), set(), defaultdict(list)
        for o, p in libraries.items():
            at = dict(zip(p.rows["id"], p.day))
            usual_days |= {int(d) for d in np.unique(p.day) if (o, int(d)) not in away}
            for asset, person, name in self.db.named_faces(o, self.settings.date_floor):
                if asset in at:
                    names_on[asset].append((person, name))
                    if (o, int(at[asset])) not in away:
                        usual[person, name].add(int(at[asset]))
        users = self.db.user_names()
        selves = {users[m].split()[0].casefold() for m in group.members if users.get(m, "").strip()}
        if group.pool:  # Immich shows a person's names only to whoever gave them, so all must know a name before it is used
            known = [{name.casefold() for _, name, *_ in self.db.people(m) if name} for m in group.members]
            names_on = {a: [x for x in v if all(x[1].casefold() in k for k in known)] for a, v in names_on.items()}
            usual = {k: v for k, v in usual.items() if all(k[1].casefold() in x for x in known)}
        me = {who for found_names in names_on.values() for who, name in found_names if name.strip() and name.split()[0].casefold() in selves}
        home = sorted({r for o, p in libraries.items() for r in trips.home_regions(p)})
        land = Counter(c for p in libraries.values() for c in p.rows["country"] if c).most_common(1)
        albums = [(name, ids) for a, name, ids in self.named_albums(group.members) if a not in group.pool]
        decided: dict[str, dict] = {"trip": {}, "chapter": {}, "day": {}}
        for tid, kind, ids in self.conn.execute(
                "SELECT t.id, t.kind, array_agg(a.asset_id::text) FROM almanac.trip t JOIN almanac.trip_asset a ON a.trip_id = t.id "
                "WHERE t.members=%s AND t.source=%s AND (t.status <> 'proposed' OR t.title IS NOT NULL) GROUP BY 1", (list(group.members), group.source)):
            decided["trip" if kind == "journey" else kind][tid] = set(ids)
        # A proposal that was written about keeps its texts, which cost money, also when it begins with another photo now.
        written: dict[str, dict] = {"trip": {}, "chapter": {}, "day": {}}
        for tid, kind, ids in self.conn.execute(
                "SELECT t.id, t.kind, array_agg(a.asset_id::text) FROM almanac.trip t JOIN almanac.trip_asset a ON a.trip_id = t.id WHERE t.members=%s AND t.source=%s AND t.status='proposed' AND t.title IS NULL "
                "AND EXISTS (SELECT 1 FROM almanac.caption c JOIN almanac.caption_text x ON x.caption_id = c.id WHERE t.id IN (c.trip_id, c.part_id)) GROUP BY 1", (list(group.members), group.source)):
            written["trip" if kind == "journey" else kind][tid] = set(ids)
        weighed = {str(a): w for a, w in self.conn.execute(
            "SELECT a.asset_id, max(c.weight) FROM almanac.caption c JOIN almanac.moment_asset a ON a.moment_id = ANY(c.moments) AND a.left_out IS NULL "
            "JOIN almanac.trip t ON t.id = c.trip_id AND t.members=%s AND t.source=%s WHERE c.weight IS NOT NULL GROUP BY 1", (list(group.members), group.source))}
        weighed = {a: w for a, w in weighed.items() if not any(a in p.prints for p in libraries.values())}  # copying old albums makes no big day
        grown = {t for t, in self.conn.execute("SELECT id FROM almanac.trip WHERE members=%s AND source=%s AND open_until IS NOT NULL", (list(group.members), group.source))}
        rows, covers, wanted, starts, signs, until = [], [], [], {}, {}, {}
        for t in found:
            kept = trips.for_album(t.photos, lib)
            assets = [lib(o).rows["id"][i] for o, i in kept]
            if len(kept) < (nearby.EACH if t.signs.get("scans") else FEWEST if only is None else FEW) or any(  # an album is this trip already
                    len(ids & set(assets)) >= max(0.8 * len(ids), 0.5 * len(assets)) for ids in inside):
                continue
            parts = [(part, k) for part in chapters.split(t.photos, lib) if len(k := trips.for_album(part, lib)) >= FEWEST]
            n = len(wanted)
            left = {trips.set_out(libraries[o], t.first) for o in t.travellers if o in libraries}
            starts[n] = left.pop() if len(left) == 1 else None
            signs[n] = t.signs
            until[n] = None if group.pool else trips.away_until(t, libraries, (date.today() - EPOCH).days)
            wanted.append(("journey" if len(parts) > 1 else "trip", None, t.photos, kept))
            if len(parts) > 1:
                wanted += [("chapter", n, part, k) for part, k in parts]
                wanted += [("day", n, big, big) for big in chapters.big_days(kept, lib, {a: weighed[a] for a in assets if a in weighed}, FEWEST)]
        ids_of = lambda kept: [lib(o).rows["id"][i] for o, i in kept]
        tids: dict[int, str] = {}
        for level in decided:
            of = [n for n, w in enumerate(wanted) if (w[0] if w[0] != "journey" else "trip") == level]
            now = [set(ids_of(wanted[n][3])) for n in of]
            same = trips.same(decided[level], now, grown)
            free = [k for k in range(len(of)) if k not in same]
            same |= {free[k]: tid for k, tid in trips.same(written[level], [now[k] for k in free], grown).items()}
            for k, n in enumerate(of):
                assets, salt = ids_of(wanted[n][3]), "" if level == "trip" else level + ":"
                alone = [group.source] if group.source == "own" else []
                tids[n] = same.get(k) or trips.trip_id([*group.members, *alone], salt + assets[0])
                if k not in same and (tids[n] in decided[level] or tids[n] in same.values()):  # starts like one a person decided on, but is another
                    tids[n] = trips.trip_id([*group.members, *alone], salt + "|".join((assets[0], assets[-1], str(len(assets)))))
        for n, (kind, parent, photos, kept) in enumerate(wanted):
            assets = ids_of(kept)
            mine, first, last = set(assets), *(int(f(lib(o).day[i] for o, i in photos)) for f in (min, max))
            live_here = me | {x for m in group.members for x in profile.lived_with(profile.load(self.conn, m), f"{day(first):%Y-%m}")}
            faces, on = defaultdict(set), set()
            for o, i in photos:
                if not lib(o).counts(i):
                    continue
                d = int(lib(o).day[i])
                on.add(d)
                for who in names_on.get(lib(o).rows["id"][i], ()) if not trips.is_print(lib, o, i) else ():
                    faces[who].add(d)
            # An album of this trip, not a phone's backup folder that happens to hold everything.
            album = max(((len(mine & ids) / len(mine), name) for name, ids in albums if len(mine & ids) >= len(ids) / 3), default=(0, ""))
            every = {lib(o).rows["id"][i] for o, i in photos}
            # Names people gave to albums that lie mostly inside this one: offered to tap on, never used by themselves.
            titled = sorted(((len(every & ids), name) for name, ids in albums if len(every & ids) >= 5 and len(every & ids) >= 0.6 * len(ids)), reverse=True)
            companions = describe.companions(len(on), faces, len(usual_days), usual, live_here)
            maybe = []
            if kind != "trip" or signs.get(n):
                hide = {name.split()[0].casefold() for v in names_on.values() for who, name in v if who in live_here and name.strip()} | selves
                everyone = {str(u): name for u, name in users.items()}
                companions = chapters.present(photos, lib, names_on, everyone, hide, few=kind == "day" or bool(signs.get(n)))
                maybe = [x for x in chapters.present(photos, lib, names_on, everyone, hide, few=None) if x not in companions][:6]
            facts = {"stops": trips.stops(photos, lib, self.index), "home": home, "photos": len(kept), "left_out": len(photos) - len(kept),
                     "held": sum(lib(o).left_out.get(lib(o).rows["id"][i]) == "maybe private" for o, i in photos),
                     "by": {str(o): sum(x == o for x, _ in kept) for o in {x for x, _ in kept}},
                     "people": companions, "maybe": maybe, "titled": [name for _, name in titled[:4]], "land": land[0][0] if land else None, "start": starts.get(n), "near": signs.get(n) or None, "weight": max((weighed.get(a, 0) for a in assets), default=0) or None,
                     "album": {"name": album[1], "share": round(album[0], 2)} if album[0] >= 0.5 else None}
            rows.append((tids[n], list(group.members), group.source, day(first), day(last), Jsonb(facts), kind, None if parent is None else tids[parent],
                         None if (end := until.get(n if parent is None else parent)) is None else day(end)))
            moments = {moment_of[a] for a in (lib(o).rows["id"][i] for o, i in photos if lib(o).counts(i)) if a in moment_of}
            if group.pool:  # an answer about photos outside the album is not for its members
                moments = {m for m in moments if whole[m] <= only}
            covers.append((tids[n], assets, moments, [lib(o).rows["id"][i] for o, i in segment.even([x for x in kept if not trips.is_print(lib, *x)] or kept, SHEET)]))
        with self.conn.transaction(), self.conn.cursor() as cur:
            # Locked, so that nobody decides about one of them in between; in the order that everybody locks them.
            status = dict(cur.execute("SELECT id, status FROM almanac.trip WHERE id = ANY(%s) ORDER BY id FOR UPDATE", ([r[0] for r in rows],)).fetchall())
            # Only undecided proposals are replaced. What a person approved, refused or renamed stays as it is.
            cur.execute("DELETE FROM almanac.trip WHERE members=%s AND source=%s AND status='proposed' AND title IS NULL "
                        "AND NOT id = ANY(%s)", (list(group.members), group.source, [r[0] for r in rows]))
            cur.executemany("INSERT INTO almanac.trip (id, members, source, first_day, last_day, facts, kind, parent, open_until) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                            "ON CONFLICT (id) DO UPDATE SET first_day=excluded.first_day, last_day=excluded.last_day, kind=excluded.kind, "
                            "parent=excluded.parent, facts=excluded.facts, updated_at=now() WHERE (trip.status='proposed' OR trip.open_until IS NOT NULL) "
                            "AND (trip.first_day, trip.last_day, trip.kind, trip.parent, trip.facts) IS DISTINCT FROM (excluded.first_day, excluded.last_day, excluded.kind, excluded.parent, excluded.facts)", rows)  # one that goes on is longer now, whoever approved it
            cur.execute("UPDATE almanac.trip t SET open_until=n.until FROM unnest(%s::text[], %s::date[]) n(id, until) WHERE t.id = n.id AND t.open_until IS DISTINCT FROM n.until", ([r[0] for r in rows], [r[8] for r in rows]))
            open_now = self._lay_out(cur, group, status, covers)
        late.apart(self.conn, [r[0] for r in rows])
        bare = {t for t, in self.conn.execute("SELECT id FROM almanac.trip WHERE cover IS NULL AND id = ANY(%s)", (sorted(open_now),))}
        with self.conn.cursor() as cur:
            cur.executemany("UPDATE almanac.trip SET cover=%s::uuid[] WHERE id=%s AND cover IS NULL", [(tiles, tid) for tid, _, _, tiles in covers if tid in bare])
        choose.run(self, sorted(open_now), covers={tid: tiles for tid, _, _, tiles in covers})
        return sum(r[6] in ("trip", "journey") for r in rows)

    def _lay_out(self, cur, group: groups.Group, status: dict[str, str], covers: list) -> set[str]:
        """The photos and moments of these trips. Read once for all of them, and only what differs is written. Returns those nobody has decided on. The choice
        beside each photo stays until choose.run makes it anew, right after this."""
        laid, had, held = {tid: (assets, moments) for tid, assets, moments, _ in covers if status.get(tid) != "refused"}, defaultdict(dict), defaultdict(set)
        for tid, a, n in cur.execute("SELECT trip_id, asset_id::text, position FROM almanac.trip_asset WHERE trip_id = ANY(%s)", (list(laid),)):
            had[tid][a] = n
        for tid, m in cur.execute("SELECT trip_id, moment_id FROM almanac.trip_moment WHERE trip_id = ANY(%s)", (list(laid),)):
            held[tid].add(m)
        open_now = {tid for tid in laid if status.get(tid, "proposed") == "proposed"}
        # What a person chose stays; photos that came since wait beside it, to be added.
        gone = [(tid, a) for tid in open_now for a in had[tid].keys() - set(laid[tid][0])]
        left = [(tid, m) for tid in open_now for m in held[tid] - laid[tid][1]]
        put = [(tid, a, n, tid in open_now) for tid, (assets, _) in laid.items() for n, a in enumerate(assets, 1) if had[tid].get(a) != n]
        new = [(tid, m) for tid, (_, moments) in laid.items() for m in sorted(moments - held[tid])]
        rows = lambda some, n: [[r[k] for r in some] for k in range(n)]
        if gone:
            cur.execute("DELETE FROM almanac.trip_asset WHERE (trip_id, asset_id) IN (SELECT * FROM unnest(%s::text[], %s::uuid[]))", rows(gone, 2))
        if left:
            cur.execute("DELETE FROM almanac.trip_moment WHERE (trip_id, moment_id) IN (SELECT * FROM unnest(%s::text[], %s::text[]))", rows(left, 2))
        if put:
            cur.execute("INSERT INTO almanac.trip_asset (trip_id, asset_id, position, short) SELECT * FROM unnest(%s::text[], %s::uuid[], %s::int[], %s::boolean[]) "
                        "ON CONFLICT (trip_id, asset_id) DO UPDATE SET position=excluded.position", rows(put, 4))
        if new:
            cur.execute("INSERT INTO almanac.trip_moment (trip_id, moment_id) SELECT * FROM unnest(%s::text[], %s::text[]) ON CONFLICT DO NOTHING", rows(new, 2))
        for tid in laid:  # also in an album that is made: a person's word on this very photo is not older than the album
            if here := [UUID(a) for a in laid[tid][0] if a not in had[tid]]:
                choose.said_first(self.conn, tid, group.members, group.source, here)
        return open_now

    def _draw(self, jobs) -> dict[str, str]:
        """{name: hash} for each sheet that could be made. A sheet of the same photos is not drawn again."""
        if not jobs:
            return {}
        todo, done, listing = [], {}, self.settings.data_dir / "sheets.json"
        try:
            drawn = json.loads(listing.read_text())
        except (OSError, ValueError):  # only saves drawing
            drawn = {}
        for name, paths, columns in jobs:
            host = [map_path(x, self.settings.path_map) for x in paths if x]
            if host and all(host):
                key = hashlib.sha256(json.dumps([host, columns]).encode()).hexdigest()
                if drawn.get(name, {}).get("of") == key and kept(self.sheets, name, drawn[name].get("sha")) is not None:
                    done[name] = drawn[name]["sha"]
                else:
                    drawn[name] = {"of": key}
                    todo.append((name, self.sheets, host, columns))
        if not todo:
            return done
        with ProcessPoolExecutor(DRAWERS) as pool:
            made = dict(filter(None, pool.map(_render, todo, chunksize=2)))
        for name, *_ in todo:
            drawn[name] = {**drawn[name], "sha": made[name]} if name in made else {}
        write(listing, json.dumps(drawn).encode())
        return done | made

    def withdraw_unlisted(self, user: UUID) -> int:
        """After an update: go-aheads of this person for moments that are in none of their trips any more. Nothing is
        spent on what they would not see."""
        return self.conn.execute(
            "UPDATE almanac.moment m SET upload='waiting', allowed_sha=NULL WHERE upload='allowed' AND allowed_by=%s "
            "AND NOT EXISTS (SELECT 1 FROM almanac.answer a WHERE a.moment_id = m.id) AND NOT EXISTS (SELECT 1 FROM almanac.trip_moment x "
            f"JOIN almanac.trip t ON t.id = x.trip_id WHERE x.moment_id = m.id AND {self.THEIRS})", (user, user, list(self.pool_members(user)))).rowcount

    def health(self, owner: UUID) -> dict:
        since = self.settings.date_floor
        library, names, sharing = self.library(owner), self.db.user_names(), set(self.db.partners())
        out = health.check(library, self.db.faces(owner, since), self.db.people(owner))
        both = [(b, names.get(b, "")) for a, b in sorted(sharing) if a == owner and (b, a) in sharing and names.get(b, "").strip()]
        named = self.db.named_faces(owner, since)
        out["lives"] = household.ask(library, named, both, names.get(owner, ""))
        # Sharing starts later than living together does: ask from when, with a guess and the day Immich knows.
        shared, out["together"] = self.db.sharing_since(), {}
        at = {i: n for n, i in enumerate(library.rows["id"])}
        for user, name in both:
            theirs = self.library(user, vectors=False)
            days = {int(library.day[at[a]]) for a, _, who in named if a in at and library.counts(at[a]) and who.split()[:1]
                    and who.split()[0].casefold() == name.split()[0].casefold()}
            for d in np.intersect1d(library.day, theirs.day):
                x, y = (trips.spots_by_day(p, d, d).get(int(d)) for p in (library, theirs))
                if x is not None and y is not None and trips.km(x[:, None], y[None]).min() <= 2:
                    days.add(int(d))
            out["together"][str(user)] = {"guess": household.first_together(days), "shared": f"{max(shared[owner, user], shared[user, owner]):%Y-%m}"}
        return out

    def build(self, group: groups.Group, sets: int = 0, report=lambda *_: None, changed: set | None = None) -> dict:
        """Everything that is free. sets: how many contact sheets to offer for detection; 0: what the budget allows. changed: whose moments may be others than
        before, or None if nobody knows; those done here are taken out of it."""
        alone = group.source == "own" and len(self.pool_members(group.members[0])) > 1  # built with their partners' already
        todo = [o for o in group.contributors if changed is None or o in changed] if not group.pool and not alone else []
        for o in todo:
            report("  moments:", self.build_moments(o))
        for o in todo:
            self.stack(o)  # only for people who asked for it
        if changed:
            changed -= set(todo)
        with self.db.once():
            n = self.build_trips(group)
        report("  trips:", n)
        for o in group.contributors if not group.pool and not alone else ():
            if said := graph.update(self, o):  # only for people who asked for it
                report("  graph:", said["written"])
        route = self.route(group.members[0])
        if not group.pool and not sets and route:
            left = self.settings.budget_usd - Ledger(self.conn).spent()
            sets = int(max(0.0, left) * 0.97 / max(1e-9, self.settings.usd_per_set(route)))
        made = self.prepare([*self.lapsed(group), *(self.choose(group, sets) if sets else [])])
        return {"trips": n, "sets": made}

    def refresh(self, trip: str, user: UUID, whose=None, report=lambda *_: None) -> dict | None:
        """One trip with what is in Immich now, for somebody who does not want to wait for the next look. whose: the people whose libraries are
        sorted at all. Free."""
        row = self.conn.execute("SELECT source, members FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
        g = row and next((g for g in self.groups_of(user) if g.source == row[0] and sorted(g.members) == sorted(row[1])), None)
        if not g:
            return None
        if g.pool or g.source == "own" and len(self.pool_members(g.members[0])) > 1:  # build leaves their moments to another group
            for o in g.contributors:
                if whose is None or o in whose:
                    self.build_moments(o)
        return self.build(g, 0, report=report)

    # --- RAW and JPEG of one shot -----------------------------------------------------------------------------

    def stacks(self, owner: UUID) -> dict:
        """How many shots were saved twice, how many pictures were taken several times, and what became of stacking them."""
        me = profile.load(self.conn, owner)
        made = self.conn.execute("SELECT count(*) FROM almanac.change WHERE op='create_stack' AND status='applied' AND owner_id=%s", (owner,)).fetchone()[0]
        left, problem = self.conn.execute("SELECT count(*), max(last_error) FROM almanac.job WHERE kind='stack' AND state IN ('queued','running','dead') AND payload->>'owner'=%s", (str(owner),)).fetchone()
        bursts = self.together(owner)
        return {"shots": len(self.library(owner, vectors=False).shots()), "bursts": len(bursts), "frames": sum(map(len, bursts)), "on": me.stacks, "with_bursts": me.stacks and me.bursts,
                "made": made, "working": left > 0, "problem": problem}

    def together(self, owner: UUID) -> list[list[str]]:
        """[[best frame, the others, their RAW files]] for every picture with more than one finished frame."""
        p, groups_ = self.library(owner, vectors=False), defaultdict(list)
        for a in p.rows["id"]:
            if a in p.behind:
                groups_[p.behind[a]].append(a)
        second = p.finished()
        return [[top, *sorted(rest, key=lambda a: a in second)] for top, rest in groups_.items() if any(a not in second for a in rest)]

    def stack(self, owner: UUID, on: bool | None = None, bursts: bool | None = None) -> None:
        """on, bursts: the person's choice, or None to follow the choice they made. The worker does it with that person's key."""
        me, queue = profile.load(self.conn, owner), Queue(self.conn)
        bursts = me.bursts if bursts is None else bursts
        if on is not None and (on, on and bursts) != (me.stacks, me.stacks and me.bursts):
            before, me.stacks, me.bursts = me.stacks, on, on and bursts
            profile.save(self.conn, owner, me)
            self.conn.execute("DELETE FROM almanac.job WHERE kind='stack' AND state IN ('queued','dead') AND payload->>'owner'=%s", (str(owner),))
            if before or not on:  # other stacks than before: the old ones go first, see almanac.worker.do_stack
                queue.enqueue("stack", f"{owner}:undo", {"owner": str(owner), "undo": True}, again=True)
        if me.stacks:
            p = self.library(owner, vectors=False)
            stacked, made = {i for i, s in zip(p.rows["id"], p.rows["stacked"]) if s}, stacks.ours(self.conn, owner)
            many = self.together(owner) if me.bursts else []
            inside = {a for s in many for a in s}
            todo = [s for s in [*many, *(s for s in p.shots() if inside.isdisjoint(s))] if on is not None or stacks.is_open(s, stacked, made)]
            for n in range(0, len(todo), SHOTS):
                stacks.ask(self.conn, owner, todo[n:n + SHOTS], again=on is True)

    # --- choosing what to look at -----------------------------------------------------------------------------

    def lapsed(self, group: groups.Group) -> list[str]:
        """Moments that were labelled once and changed since: their go-ahead is gone, so they need a new sheet to look at."""
        return [m for m, in self.conn.execute(
            "SELECT DISTINCT m.id FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id JOIN almanac.trip t ON t.id = x.trip_id "
            "WHERE t.members=%s AND t.source=%s AND t.status='proposed' AND m.owner_id = ANY(%s) AND m.upload='waiting' "
            "AND (m.sheet_sha IS NULL AND EXISTS (SELECT 1 FROM almanac.answer a WHERE a.moment_id = m.id) OR m.sheet_sha IS NOT NULL AND m.tiles IS NULL)", (list(group.members), group.source, list(group.contributors)))]

    def choose(self, group: groups.Group, limit: int) -> list[str]:
        """Moments worth a paid look: trips first, newest first, spread over each trip's days."""
        rows = self.conn.execute("""
            SELECT t.id, m.id, m.starts_at::date, (m.context->>'photos')::int,
                   m.upload = 'refused' OR EXISTS (SELECT 1 FROM almanac.answer a WHERE a.moment_id = m.id)
            FROM almanac.trip t JOIN almanac.trip_moment x ON x.trip_id = t.id JOIN almanac.moment m ON m.id = x.moment_id
            WHERE t.members=%s AND t.source=%s AND t.status='proposed' AND m.owner_id = ANY(%s) AND COALESCE((m.context->>'pictures')::int, (m.context->>'photos')::int) >= %s
            ORDER BY t.last_day DESC, t.id, m.starts_at""",
                                 (list(group.members), group.source, list(group.contributors), ENOUGH)).fetchall()
        queues: dict[str, list] = {}
        for tid in dict.fromkeys(r[0] for r in rows):
            by_day = defaultdict(list)
            for _, m, d, n, done in (r for r in rows if r[0] == tid):
                by_day[d].append((-n, m, done))
            ranked = [(rank, x[0], x[1], x[2]) for v in by_day.values() for rank, x in enumerate(sorted(v))]
            queues[tid] = [(m, done) for _, _, m, done in sorted(ranked)]
        out: list[str] = []
        while any(queues.values()):  # one more per trip each round, so short trips are not crowded out
            for q in queues.values():
                if q:
                    m, done = q.pop(0)
                    if not done and m not in out:
                        out.append(m)
                        if len(out) >= limit:
                            return out
        return out

    def redraw(self, moments: list[str]) -> int:
        """Draw new sheets also for sets somebody allowed. Their go-ahead was for the old sheet, so it ends, and what was written from
        it waits until the new one was looked at."""
        self.conn.execute("UPDATE almanac.moment SET upload='waiting', allowed_sha=NULL WHERE id = ANY(%s) AND upload='allowed'", (moments,))
        # Without any picture on the disk there is nothing to draw, and nothing to look at either.
        self.conn.execute("UPDATE almanac.moment SET sheet_sha=NULL, tiles=NULL WHERE id = ANY(%s) AND upload='waiting'", (moments,))
        return self.prepare(moments)

    def _tiles(self, m: str) -> list[UUID]:
        return segment.even([r[0] for r in self.conn.execute(  # one frame of each picture
            "SELECT asset_id FROM almanac.moment_asset a WHERE moment_id=%s AND left_out IS NULL AND NOT EXISTS (SELECT 1 FROM almanac.moment_asset b "
            "WHERE b.moment_id = a.moment_id AND b.asset_id = a.behind AND b.left_out IS NULL) "
            # On the trip of others only what was shared with them.
            "AND NOT EXISTS (SELECT 1 FROM almanac.trip_moment x JOIN almanac.trip t ON t.id = x.trip_id JOIN almanac.moment m ON m.id = x.moment_id WHERE x.moment_id = a.moment_id AND t.parent IS NULL "
            "AND t.source <> 'album' AND m.owner_id <> ALL(t.members) AND NOT EXISTS (SELECT 1 FROM almanac.trip_asset y WHERE y.trip_id = t.id AND y.asset_id = a.asset_id)) ORDER BY position", (m,))], SHEET)

    def prepare(self, chosen: list[str]) -> int:
        """Draw the contact sheets. Only what is drawn here can be allowed, and only what is allowed can be sent. Drawing allows nothing:
        that takes a person, or a run somebody started."""
        jobs, tiles = [], {}
        # A sheet somebody allowed stays the sheet they saw.
        settled = {r[0] for r in self.conn.execute("SELECT id FROM almanac.moment WHERE id = ANY(%s) AND upload='allowed' AND allowed_sha = sheet_sha", (chosen,))}
        for m in chosen:
            if m in settled:
                continue
            tiles[m] = self._tiles(m)
            jobs.append((m, self.db.thumbnails(tiles[m]), 4))
        made = self._draw(jobs)
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.executemany("UPDATE almanac.moment SET sheet_sha=%s, tiles=%s, upload=CASE WHEN upload='allowed' AND allowed_sha=%s "
                            "THEN 'allowed' WHEN upload='refused' THEN 'refused' ELSE 'waiting' END WHERE id=%s "
                            "AND (sheet_sha IS DISTINCT FROM %s OR tiles IS DISTINCT FROM %s::uuid[] OR upload='allowed' AND allowed_sha IS DISTINCT FROM %s)",
                            [(sha, tiles[m], sha, m, sha, tiles[m], sha) for m, sha in made.items()])
        return len(made)

    def mend(self) -> int:
        """Sheets that are gone, or are not the picture they should be, drawn again from the photos they had. A go-ahead for which nobody looked at the sheet is
        about those photos: it stays while they all still count, and so do the texts. Who did look is asked again, unless the very same picture comes out. What cannot be drawn now is
        tried again later."""
        seen = self.files.sheets = getattr(self.files, "sheets", None) or Seen()
        bad = {m: x for m, *x in self.conn.execute(
            "SELECT m.id, m.sheet_sha, m.upload, m.looked_by, CASE WHEN m.tiles <@ ARRAY(SELECT a.asset_id FROM almanac.moment_asset a WHERE a.moment_id = m.id AND a.left_out IS NULL) "
            "THEN m.tiles END FROM almanac.moment m WHERE m.sheet_sha IS NOT NULL AND (m.upload='waiting' OR m.upload='allowed' AND m.allowed_sha = m.sheet_sha) ORDER BY m.id").fetchall()
            if not seen.there(self.sheets, m, x[0])}
        some = {m: bad[m][3] or self._tiles(m) for m in list(bad)[:MEND]}
        made = self._draw([(m, self.db.thumbnails(tiles), 4) for m, tiles in some.items() if tiles])
        for m, new in made.items():
            old, upload, by, same = bad[m]
            if new == old:
                continue
            stays = upload == "allowed" and by is None and bool(same)
            with self.conn.transaction():
                if self.conn.execute("UPDATE almanac.moment SET sheet_sha=%s, tiles=%s, allowed_sha=%s, upload=%s WHERE id=%s AND sheet_sha=%s AND upload=%s AND looked_by IS NOT DISTINCT FROM %s "
                                     "AND %s::uuid[] <@ ARRAY(SELECT a.asset_id FROM almanac.moment_asset a WHERE a.moment_id = almanac.moment.id AND a.left_out IS NULL)",
                                     (new, some[m], new if stays else None, "allowed" if stays else "waiting", m, old, upload, by, some[m])).rowcount and stays:
                    self.conn.execute("UPDATE almanac.caption SET sheets = jsonb_set(sheets, ARRAY[%s::text], to_jsonb(%s::text)), sha = CASE WHEN sha=%s THEN %s ELSE sha END WHERE sheets->>%s = %s",
                                      (m, new, old, new, m, old))
                    # What could not be written from it need not wait for a day.
                    self.conn.execute("UPDATE almanac.trip t SET wrote_at = t.wrote_at - interval '1 day' WHERE EXISTS (SELECT 1 FROM almanac.caption c WHERE c.trip_id = t.id "
                                      "AND c.stopped='redrawn' AND c.moments = ARRAY[%s::text])", (m,))
        return len(made)

    # --- a person's answers -------------------------------------------------------------------------------------

    def cloud_allowed(self, owner: UUID) -> bool:
        return cloud_allowed(self.settings.consent_mode, profile.load(self.conn, owner).consent)

    def route(self, owner: UUID) -> str:
        chosen = profile.load(self.conn, owner).route
        return chosen if chosen in self.settings.routes else self.settings.default_route

    def recipients(self, owners) -> list[str]:
        """Every provider that can get pictures of these people: for detection by the route each of them chose, and for captions."""
        used = {*(m for o in owners if (route := self.route(o)) for m in self.settings.routes[route].models), *(m for v in self.settings.writers.values() for m in v), *([self.settings.judge] if self.settings.judge else [])}
        return sorted({self.settings.models[m].provider for m in used})

    def viewable(self, user: UUID, moments: list[str]) -> set[str]:
        """Which of these moments this person can still open in Immich, every counted photo of them. Of what somebody else gave to a shared
        album, those on the sheet: labels and texts come from these alone (prepare, Composer._sets)."""
        photos, circle = {}, self.pool_members(user) if moments else ()
        for m, ids, owner, tiles in self.conn.execute("SELECT m.id, array_agg(a.asset_id), m.owner_id, m.tiles FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id "
                                                      "WHERE m.id = ANY(%s) AND a.left_out IS NULL GROUP BY m.id", (moments,)):
            photos[m] = set(tiles) if tiles and self.settings.send_shared and owner not in circle else set(ids)
        seen = self.db.visible_to(user, sorted(set().union(*photos.values()))) if photos else set()
        return {m for m, ids in photos.items() if ids <= seen}

    def recall(self, user: UUID, owners: set[UUID]) -> int:
        """Check this person's go-aheads that are still waiting or being worked on. Withdraw those whose owner no longer
        shares or agrees (is not in owners), or with a photo hidden, locked or deleted since. Renew the others: the worker
        sends a set only soon after this, because it cannot look at Immich's sharing itself."""
        rows = self.conn.execute(
            "SELECT id, owner_id FROM almanac.moment WHERE upload='allowed' AND allowed_by=%s AND id IN "
            "(SELECT payload->>'moment' FROM almanac.job WHERE kind='detect' AND state IN ('queued','running') UNION ALL "
            "SELECT jsonb_object_keys(c.sheets) FROM almanac.job j JOIN almanac.caption c ON c.id = j.payload->>'caption' WHERE j.kind='caption' AND j.state IN ('queued','running') UNION ALL "
            "SELECT jsonb_object_keys(c.sheets) FROM almanac.job j JOIN almanac.caption c ON c.trip_id = j.payload->>'trip' AND c.kind='occasion' WHERE j.kind='weigh' AND j.state IN ('queued','running'))", (user,)).fetchall()
        if not rows:
            return 0
        good = self.viewable(user, [m for m, owner in rows if owner in owners])
        self.conn.execute("UPDATE almanac.moment SET checked_at=now() WHERE id = ANY(%s) AND upload='allowed'", (sorted(good),))
        return self.conn.execute("UPDATE almanac.moment SET upload='waiting', allowed_sha=NULL WHERE id = ANY(%s) AND upload='allowed'",
                                 ([m for m, _ in rows if m not in good],)).rowcount

    # A person looked at this very sheet and agreed to everybody who would get it now.
    _SEEN = "(upload='allowed' AND allowed_sha=sheet_sha AND looked_by IS NOT NULL AND %s::text[] <@ allowed_to)"

    def look(self, owners: set[UUID], allow: dict[str, str], refuse: list[str], by: UUID | None = None, told: list[str] | None = None) -> int:
        """Record which sets may be sent, and by whose word (none: a run that needs no look; a person's own look is not forgotten by that). A go-ahead counts only for the exact sheet that was on the page."""
        sent, told = 0, sorted(told) if told is not None else self.recipients(owners)
        with self.conn.transaction():
            self.conn.execute("UPDATE almanac.moment SET upload='refused', allowed_sha=NULL WHERE id = ANY(%s) AND owner_id = ANY(%s)",
                              (list(refuse), list(owners)))
            self.conn.execute("INSERT INTO almanac.refused_asset SELECT a.asset_id, m.owner_id FROM almanac.moment_asset a "
                              "JOIN almanac.moment m ON m.id = a.moment_id WHERE m.id = ANY(%s) AND m.owner_id = ANY(%s) "
                              "AND a.left_out IS NULL ON CONFLICT DO NOTHING", (list(refuse), list(owners)))
            for m, sha in allow.items():
                if m in refuse:
                    continue
                row = self.conn.execute("UPDATE almanac.moment SET upload='allowed', allowed_sha=%s, "
                                        f"looked_by=COALESCE(%s, CASE WHEN {self._SEEN} THEN looked_by END), "
                                        f"allowed_by=COALESCE(%s, CASE WHEN {self._SEEN} THEN looked_by END, owner_id), checked_at=now(), "
                                        f"allowed_to=CASE WHEN %s::uuid IS NULL AND {self._SEEN} THEN allowed_to ELSE %s END WHERE id=%s AND sheet_sha=%s "
                                        "AND owner_id = ANY(%s) AND upload <> 'refused' RETURNING owner_id", (sha, by, told, by, told, by, told, told, m, sha, list(owners))).fetchone()
                if row:
                    route = self.route(row[0])
                    sent += Queue(self.conn, self.work, self.payer).enqueue("detect", f"{m}:{sha[:16]}:{route}", {"moment": m, "sha": sha, "route": route}, again=True)
        return sent

    # On the days of somebody's trips only: the others change neither an album nor what is sent now. Also when there is an album already, which
    # an update adds to, and on the days a trip that still goes on may yet have. What was kept private is listed only for its owner.
    # The days of trips are listed once and joined: asked about every photo by itself, this took ten seconds and more on a large
    # server. One key for person and day, as with two the planner may join by the person alone.
    _DAYS = """WITH days AS MATERIALIZED (SELECT DISTINCT o::text || d::date AS at
                   FROM almanac.trip t, unnest(t.members) o, generate_series(t.first_day, GREATEST(t.last_day, t.open_until), interval '1 day') d
                   WHERE t.status <> 'refused' AND (%(trip)s::text IS NULL OR t.id = %(trip)s))"""
    _HELD = """FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id LEFT JOIN days ON days.at = m.owner_id::text || m.starts_at::date
               WHERE (a.left_out IN ('maybe private','screenshot','document') OR a.left_out = 'kept private' AND m.owner_id = %(user)s)
               AND m.owner_id = ANY(%(owners)s) AND (%(everywhere)s OR days.at IS NOT NULL)"""
    _PILE = f"CASE WHEN a.left_out IN ('screenshot','document') THEN '{OUT_FOR_GOOD}' WHEN a.left_out = 'kept private' THEN '{KEPT}' WHEN a.score <= {LIKELY} THEN '{FINE}' ELSE a.why END"

    def of_days(self, trip: str, photos: list[UUID]) -> set[UUID]:
        """Those of these photos taken on the days of this trip by somebody who was on it: what "held" shows for a trip."""
        return {a for a, in self.conn.execute(f"{self._DAYS} SELECT a.asset_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id JOIN days ON days.at = m.owner_id::text || m.starts_at::date WHERE a.asset_id = ANY(%(photos)s)",
                                              {"trip": trip, "photos": photos})}

    def held_where(self, user: UUID, owners: set[UUID]) -> dict:
        """What may be private: how many on the days of this person's trips, on their other days, and in libraries they have no word on."""
        mine = "m.owner_id = ANY(%(owners)s) AND (a.left_out = 'maybe private' OR m.owner_id = %(user)s)"
        all_, mine, here = self.conn.execute(
            f"""{self._DAYS} SELECT count(DISTINCT a.asset_id), count(DISTINCT a.asset_id) FILTER (WHERE {mine}), count(DISTINCT a.asset_id) FILTER (WHERE {mine} AND days.at IS NOT NULL)
                FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id LEFT JOIN days ON days.at = m.owner_id::text || m.starts_at::date
                WHERE a.left_out IN ('maybe private','kept private')""", {"owners": sorted(owners), "trip": None, "user": user}).fetchone()
        return {"trips": here, "other": mine - here, "others": all_ - mine}

    def held(self, user: UUID, owners: set[UUID], pile: str | None = None, skip: int = 0, size: int = 120, order: str = "likely", trip: str | None = None, everywhere: bool = False) -> dict:
        """Photos the privacy filter holds back and this person can open in Immich: how many in each pile, and one page
        of a pile, likely mistakes first, or by "time"; "~" behind it turns the order round. everywhere: also on days without a trip. trip: only those of its days that may be private or were
        kept so, each pile being one reason, and all of them without a pile. Without a trip an empty pile, or none, stands for the one to begin with. under: the first photo on this page that shows the same."""
        by = {"time": "m.starts_at, a.position", "time~": "m.starts_at DESC, a.position DESC", "likely~": "a.score DESC, m.starts_at, a.position"}.get(order, "a.score, m.starts_at, a.position")
        rows = self.conn.execute(f"{self._DAYS} SELECT a.asset_id, a.why, {self._PILE}, a.moment_id, a.left_out = 'kept private' {self._HELD} ORDER BY {by}",
                                 {"owners": sorted(owners), "trip": trip, "user": user, "everywhere": everywhere and not trip}).fetchall()
        likely = {r[0] for r in rows if r[2] == FINE}
        if trip:
            rows = [(i, why, KEPT if kept else why, moment, kept) for i, why, kind, moment, kept in rows if kind != OUT_FOR_GOOD]
        seen = self.db.visible_to(user, [r[0] for r in rows])
        rows = [r for r in rows if r[0] in seen]
        piles = dict(Counter(r[2] for r in rows).most_common())
        if not trip and pile not in piles:
            pile, skip = min(piles, key=lambda k: (k == OUT_FOR_GOOD, k == KEPT, k != FINE, -piles[k]), default=None), 0
        page = [r for r in rows if r[2] == pile or trip and not pile][skip:skip + size]
        return {"piles": piles, "pile": pile, "photos": [{**x, "fine": UUID(x["id"]) in likely} for x in self._one_view(page)]}

    def _one_view(self, page: list[tuple]) -> list[dict]:
        """Photos to judge, with those of one occasion that look the same under the first of them, as in similarity.frames."""
        vecs, tops, out = self.db.vectors_of([r[0] for r in page]), defaultdict(list), []
        for i, why, _, moment, kept in page:
            v = segment.unit(np.array(vecs[str(i)], np.float32)) if str(i) in vecs else None
            top = None if v is None else next((t for t, k, w in tops[moment] if k == kept and float(v @ w) >= frames.ALIKE), None)
            if v is not None and not top:
                tops[moment].append((str(i), kept, v))
            out.append({"id": str(i), "why": why, "kept": kept, "under": top})
        return out

    def review(self, owners: set[UUID], fine: list[str], keep: list[str], by: UUID | None = None) -> int:
        """A person's word on held-back photos, which every later build follows. The moments they are in need a new
        sheet, and with it a new look. A word on one version of a shot counts for all of them, and a "no" ends at once whatever was
        allowed or proposed with it. by: who says so. Only the owner of a photo takes a "private" back."""
        shots = self.db.versions(sorted(owners), [UUID(x) for x in (*fine, *keep)], self.settings.date_floor)
        both = lambda some: sorted({*some, *(x for s in shots if not some.isdisjoint(s) for x in s)})
        keep = both(set(map(str, keep)))
        fine = sorted(set(both(set(map(str, fine)))) - set(keep))
        with self.conn.transaction():
            done = self.conn.execute("""
                WITH said AS (SELECT a.moment_id, a.asset_id, m.owner_id, a.asset_id = ANY(%s::uuid[]) AS fine, a.left_out IS NULL AS shown
                    FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id
                    WHERE m.owner_id = ANY(%s) AND (a.asset_id = ANY(%s::uuid[]) AND (a.left_out IN ('maybe private','screenshot','document') OR a.left_out = 'kept private' AND m.owner_id = %s AND a.asset_id = ANY(%s::uuid[]))
                        OR a.asset_id = ANY(%s::uuid[]) AND a.left_out IS NULL)),
                kept AS (INSERT INTO almanac.reviewed_asset SELECT asset_id, owner_id, fine FROM said ON CONFLICT (asset_id) DO UPDATE SET fine=excluded.fine)
                UPDATE almanac.moment_asset a SET left_out=CASE WHEN said.fine THEN NULL ELSE 'kept private' END
                FROM said WHERE a.moment_id = said.moment_id AND a.asset_id = said.asset_id RETURNING a.moment_id, said.fine OR said.shown""",
                                     (fine, sorted(owners), [*fine, *keep], by, fine, keep)).fetchall()
            self.conn.execute("UPDATE almanac.moment SET sheet_sha=NULL, allowed_sha=NULL, upload=CASE WHEN upload='refused' THEN upload "
                              "ELSE 'waiting' END WHERE id = ANY(%s)", ([m for m, ok in done if ok],))
            self._void(sorted({m for m, ok in done if ok}))
            if keep:
                self.conn.execute("DELETE FROM almanac.trip_asset USING almanac.trip t WHERE t.id = trip_id AND t.status <> 'refused' AND asset_id = ANY(%s::uuid[])", (keep,))
                self.conn.execute("UPDATE almanac.trip SET cover=ARRAY(SELECT x FROM unnest(cover) x WHERE x <> ALL(%s::uuid[])) WHERE cover && %s::uuid[]", (keep, keep))
        for o in owners:
            if p := self._libraries.get(o):
                p.held = self.held_shots(o, p)
        return len(done)

    def knows(self, user: UUID) -> set[str]:
        """First names this person can see in Immich: people they named themselves, and the accounts of this server."""
        return {n.split()[0].casefold() for n in [*(n for _, n, *_ in self.db.people(user)), *self.db.user_names().values()] if n and n.strip()}

    def trip(self, tid: str, as_typed=True, viewer: UUID | None = None) -> dict | None:
        """One proposal as a person sees it: their own words if they typed any, else made from the facts so far."""
        row = self.conn.execute("SELECT id, members, source, first_day, last_day, facts, title, description, status, kind, parent, typed_by, COALESCE(open_until >= current_date, false), live "
                                "FROM almanac.trip WHERE id=%s", (tid,)).fetchone()
        if row and not as_typed:
            row = (*row[:6], None, None, *row[8:])
        return next(self._views([row], *self.own(row[1]), viewer), None) if row else None

    def outline(self, some: list[groups.Group], viewer: UUID) -> list[dict]:
        """Every trip of these groups that this person may see, with just enough to count them, put them in order and cut them into pages: a question or
        two, however many there are. The latest first."""
        key, of = lambda members, source: f"{source}:{','.join(map(str, sorted(members)))}", defaultdict(list)
        for tid, members, source, first, last, status, kind, parent, near, album, weight, photos, chosen, prints in self.conn.execute(
                "SELECT t.id, t.members, t.source, t.first_day, t.last_day, t.status, t.kind, t.parent, t.facts->'near', t.facts->'album', (t.facts->>'weight')::float8, (t.facts->>'photos')::int, "
                "count(a.trip_id) FILTER (WHERE a.short AND (a.chosen IS NOT NULL OR a.value IS NULL)), count(a.trip_id) FILTER (WHERE a.chosen='print') FROM almanac.trip t LEFT JOIN almanac.trip_asset a ON a.trip_id = t.id "
                "WHERE t.source || ':' || array_to_string(t.members, ',') = ANY(%s) GROUP BY t.id ORDER BY t.last_day DESC, t.id", ([key(g.members, g.source) for g in some],)):
            of[key(members, source)].append({"id": tid, "mine": viewer in members, "source": source, "first": str(first), "last": str(last), "status": status, "kind": kind, "parent": parent, "near": bool(near),
                                             "album": bool(album) and viewer in members, "weight": weight or 0, "photos": photos or 0, "chosen": chosen, "prints": prints})
        found = [t for g in some for t in of[key(g.members, g.source)]]
        others = [t["id"] for t in found if not t["mine"]]
        may = self.opened_to(viewer, others) if others else set()
        found = [t for t in found if t["mine"] or t["id"] in may]
        wider = self.repeats(found)  # shown inside the larger one: what everybody there can already see
        return sorted(({**t, "beside": wider.get(t["id"])} for t in found if t["parent"] not in wider), key=lambda t: t["first"], reverse=True)

    def trips(self, members, source="own", viewer: UUID | None = None, known: set[str] | None = None, opened: bool = False, only: list[str] | None = None) -> list[dict]:
        """known: the names the viewer knows, if they were looked up already. opened: only those the viewer may see. only: of these."""
        ours = self.own(members)
        rows = self.conn.execute("SELECT id, members, source, first_day, last_day, facts, title, description, status, kind, parent, typed_by, COALESCE(open_until >= current_date, false), live FROM almanac.trip "
                                 "WHERE members=%s AND source=%s AND (%s::text[] IS NULL OR id = ANY(%s)) ORDER BY last_day DESC, id", (sorted(members), source, only, only)).fetchall()
        if opened and viewer not in members:
            may = self.opened_to(viewer, [r[0] for r in rows])
            rows = [r for r in rows if r[0] in may]
        return list(self._views(rows, *ours, viewer, known))

    def repeats(self, trips: list[dict]) -> dict[str, str]:
        """{proposal: the larger one on the same page that already tells it}: the same days, and at least half of the smaller
        one's photos. They come from another pool, such as a shared album of the same trip."""
        tops = [t for t in trips if t["parent"] is None]
        photos = {t: set(ids) for t, ids in self.conn.execute(
            "SELECT trip_id, array_agg(asset_id) FROM almanac.trip_asset WHERE trip_id = ANY(%s) GROUP BY 1", ([t["id"] for t in tops],))}
        inside = lambda a, b: b["first"] <= a["first"] and a["last"] <= b["last"]
        return {a["id"]: b["id"] for a in tops for b in sorted(tops, key=lambda t: len(photos.get(t["id"], ()))) if a["status"] == "proposed" and b["status"] != "refused" and a["id"] != b["id"] and inside(a, b)
               and len(photos.get(a["id"], ())) < len(photos.get(b["id"], ()))
               and 2 * len(photos.get(a["id"], set()) & photos[b["id"]]) >= len(photos.get(a["id"], ())) > 0}

    def _views(self, rows, own, hobbies, profiles, viewer: UUID | None = None, may_know: set[str] | None = None):
        """Trips of the same people as a person sees them. What each needs from the databases is asked for all of them at once: one question
        a trip would be thousands for a page.

        viewer: who looks. Somebody who was not on the trip gets no names, album titles or words that only its owner has."""
        if not rows:
            return
        ids, members, source = [r[0] for r in rows], rows[0][1], rows[0][2]
        guest = viewer is not None and viewer not in members
        if guest and may_know is None:
            may_know = self.knows(viewer)
        answers, c = defaultdict(list), self.conn
        for t, *answer in c.execute("SELECT x.trip_id, a.moment_id, a.source, a.answer, a.photos FROM almanac.answer a JOIN almanac.trip_moment x USING (moment_id) JOIN almanac.moment m ON m.id = a.moment_id WHERE x.trip_id = ANY(%s) "
                                    "AND (a.source='person' OR a.photos <@ ARRAY(SELECT s.asset_id FROM almanac.moment_asset s WHERE s.moment_id = a.moment_id AND s.left_out IS NULL)) "
                                    "ORDER BY m.starts_at, m.id, a.source", (ids,)):  # none taken out since
            answers[t].append(answer)
        # In an album, and for a guest, an answer counts only while its readers can open every photo it was made from.
        readers, behind = members if source == "album" else [viewer] if guest else [], sorted({p for some in answers.values() for *_, photos in some for p in photos or ()})
        if readers:
            seen = set.intersection(*(self.db.visible_to(who, behind) for who in readers))
            answers = {t: [a for a in some if a[3] and set(a[3]) <= seen] for t, some in answers.items()}
        counts = {t: more for t, *more in c.execute(
            "SELECT t.id, count(a.trip_id) FILTER (WHERE a.chosen IS NOT NULL OR a.value IS NULL), count(a.trip_id) FILTER (WHERE a.chosen='print'), "
            "count(a.trip_id) FILTER (WHERE a.short AND (a.chosen IS NOT NULL OR a.value IS NULL)), t.size, t.approved_by FROM almanac.trip t LEFT JOIN almanac.trip_asset a ON a.trip_id = t.id WHERE t.id = ANY(%s) GROUP BY t.id", (ids,))}
        guests, album = defaultdict(dict), source == "album"
        if not guest and not album:
            for t, o, n in c.execute("SELECT trip_id, facts->>'owner', count(*) FROM almanac.trip_asset WHERE trip_id = ANY(%s) AND short AND chosen IS NOT NULL AND facts->>'owner' <> ALL(%s) GROUP BY 1, 2", (ids, [str(m) for m in members])):
                guests[t][o] = n
        special = compose.specials(c, [r[0] for r in rows if r[10] is None]) if not guest and not album else {}
        wrote = {} if album else compose.shown(self, ids, [*members, viewer] if guest else members, profiles, may_know if guest else None)
        near = {r[0]: {x for p in profiles for x in profile.lived_with(p, f"{r[3]:%Y-%m}")} for r in rows}
        called = self.db.names_of(set().union(*near.values()))  # as marked now, which may be after the trip was built
        owners = self._album_owners([r[0] for r in rows if r[8] == "proposed"], members, viewer)
        for r in (r for r in rows if r[0] in counts):  # one may have gone while we asked
            yield self._view(r, own, hobbies, profiles, viewer, may_know, {"answers": answers.get(r[0], []), "counts": counts[r[0]], "guests": guests.get(r[0], {}), "special": special.get(r[0]), "wrote": wrote.get(r[0]), "owner": owners.get(r[0]),
                                                                               "live_here": set().union(*(called[x] for x in near[r[0]]))})

    def _view(self, row, own, hobbies, profiles, viewer: UUID | None, may_know: set[str] | None, beside: dict) -> dict:
        """One of them. beside: what was asked for it, see _views."""
        tid, members, source, first, last, saved, title, text, status, kind, parent, typed_by, under_way, live = row
        guest = viewer is not None and viewer not in members
        if guest:
            known = may_know
            saved = {**saved, "titled": [], "album": None, **{k: [x for x in saved.get(k, []) if x.split()[0].casefold() in known] for k in ("people", "maybe")}}
            own, hobbies = self.own([viewer])[:2]
            if typed_by != viewer:
                title = text = None
        answers = defaultdict(dict)
        for m, model, answer, _ in beside["answers"]:
            answers[m][model] = answer
        saved = {**saved, **{k: [x for x in saved.get(k, []) if x.casefold() not in beside["live_here"]] for k in ("people", "maybe")}}
        known = taxonomy.names(own)  # a tag that no member here added is not shown, not even its key
        seen = [sorted({a for a in detect.labels(v, hobbies).get("activity", {"yes": []})["yes"] if a != "other/other" and a in known})  # sorted: the same words each time
                for v in answers.values()]
        f = describe.facts(saved["stops"], seen, saved["people"], saved["home"], kind, saved.get("land"), saved.get("start"))
        dates = describe.when((first - EPOCH).days, (last - EPOCH).days)
        wrote, k, (good, prints, chosen, size, approved_by) = beside["wrote"], beside["special"], beside["counts"]
        n, auto, top = compose.keys(k, self.settings) if k else (0, 0, False)
        return {"keys": {"n": n, "auto": auto, "wish": k["wish"], "top": top, **{x: k[x] for x in ("days", "big", "feasts", "standout")}} if k else None, "chosen": chosen, "size": {"good": good, "auto": min(good, choose.size((last - first).days + 1, kind in ("chapter", "day"))), "wish": size}, "prints": prints, "immich": self._made(tid, viewer) if status == "published" else None, "owner": beside["owner"] if status == "proposed" else str(approved_by) if approved_by and status != "refused" else None, "behind": status == "published" and albums.behind(self.conn, tid), "wait": self._wait(tid) if status in ("approved", "published") else None, "written": wrote is not None, "flags": wrote["flags"] if wrote and title is None else [], "id": tid, "kind": kind, "parent": parent, "maybe": saved["maybe"], "titled": saved.get("titled", []), "first": str(first), "last": str(last), "members": [str(m) for m in members], "source": source, "status": status, "dates": dates, "weight": saved.get("weight"),
                "title": title or f"{wrote['title'] if wrote else saved['album']['name'] if saved.get('album') and (saved.get('near') or {}).get('scans') else describe.near({**saved['near'], 'birthday': None} if guest else saved['near'], saved['people'], f, taxonomy.names({}), bool(saved['stops'])) if saved.get('near') else describe.title(f)}, {dates}", "typed": title is not None,
                "description": text if text is not None else wrote["description"] if wrote else (describe.description(f, own) + (ASK if source == "album" else "")).strip(),
                # Whose photos came in through a shared album: their own keys add them, so they are asked into the album too.
                "guests": beside["guests"],
                "near": None if not saved.get("near") else describe.signs(saved["near"], taxonomy.names({}), guest), "ideas": describe.ideas(f), "looked_at": len(seen),
                "activities": [describe.short(a, own) for a, _ in f["activities"][:8]],
                "placed": bool(saved["stops"]), "open": under_way, "live": live, "held": saved.get("held", 0), **{k: saved[k] for k in ("photos", "left_out", "by", "people", "album")}}

    def decide(self, tid: str, members, action: str, title=None, text=None, by: UUID | None = None, live: bool = False) -> bool:
        """live: the album grows by itself until the trip is over, see almanac.live. save, approve or refuse a proposal. Approving queues the album, in the account of whoever said yes. Words can still be saved after
        that; "update" brings an album that is in Immich already to what is chosen here."""
        if action not in ("save", "approve", "refuse", "reopen", "update"):
            raise ValueError("unknown action")
        with self.conn.transaction():
            row = self.conn.execute("SELECT status, members FROM almanac.trip WHERE id=%s FOR UPDATE", (tid,)).fetchone()
            if not row or set(row[1]) != set(members) or action not in {"proposed": ("save", "approve", "refuse", "reopen"), "refused": ("save", "approve", "refuse", "reopen"), "approved": ("save", "reopen"), "published": ("save", "update")}[row[0]]:
                return False
            if action == "reopen" and self.conn.execute("SELECT 1 FROM almanac.job WHERE kind='publish' AND state='running' "
                                                        "AND payload->>'trip'=%s", (tid,)).fetchone():
                return False  # the album is being made right now
            if title is not None and action in ("save", "approve", "update"):
                title = "".join(c for c in " ".join(title.split()) if c.isprintable())[:200]
                text = "".join(c for c in (text or "") if c.isprintable() or c == "\n").strip()[:2000]
                if not title:
                    raise ValueError("an album needs a name")
                auto = self.trip(tid, as_typed=False, viewer=by)
                typed = (title, text) != (auto["title"], auto["description"])
                shown = self.trip(tid, viewer=by)
                if (title, text) != (shown["title"], shown["description"]):  # what it was called until now can be put back
                    self.conn.execute("INSERT INTO almanac.trip_words (trip_id, title, description, said_by) SELECT id, %s, %s, CASE WHEN typed THEN typed_by END FROM almanac.trip WHERE id=%s", (shown["title"], shown["description"] or "", tid))
                if typed or action == "approve" or row[0] in ("approved", "published"):
                    self.conn.execute("UPDATE almanac.trip SET title=%s, description=%s, typed=%s, typed_by=%s, updated_at=now() WHERE id=%s", (title, text, typed, by, tid))
                elif action == "save":
                    self.conn.execute("UPDATE almanac.trip SET title=NULL, description=NULL, typed=false, updated_at=now() WHERE id=%s", (tid,))
            if action == "update" and not self.conn.execute("SELECT 1 FROM almanac.change WHERE op='create_album' AND status='applied' AND target->>'trip'=%s", (tid,)).fetchone():
                raise ValueError("this album is not in Immich")
            if action in ("approve", "update"):
                if title is None:
                    raise ValueError("approve the words that were shown")
                hidden = self.unseen(tid, {*row[1], *([by] if by else [])})
                if hidden:  # sharing in Immich changed since the proposal was made
                    self.conn.execute("DELETE FROM almanac.trip_asset WHERE trip_id=%s AND asset_id = ANY(%s)", (tid, hidden))
                if not self.conn.execute("SELECT 1 FROM almanac.trip_asset WHERE trip_id=%s AND short AND (chosen IS NOT NULL OR value IS NULL) LIMIT 1", (tid,)).fetchone():
                    raise ValueError("no photo is chosen for this album")
                n = self.conn.execute("SELECT count(*) FROM almanac.job WHERE kind='publish' AND payload->>'trip'=%s", (tid,)).fetchone()[0]
                Queue(self.conn).enqueue("publish", f"{tid}:{n}", {"trip": tid, **({"update": True} if action == "update" else {}), **({"guests": True} if self.settings.admins_lend and by and self.db.is_admin(by) else {})})
            if action == "update":
                self.conn.execute("UPDATE almanac.trip SET checked_at=now() WHERE id=%s", (tid,))
            whose = self.album_owner(tid, row[1], by) if action == "approve" else None
            if action in ("approve", "update") and (by is None or by in row[1]):  # a guest who asks for an album gets one of their own
                readers.work_out(self, tid)
            status = {"approve": "approved", "refuse": "refused", "reopen": "proposed"}.get(action)
            if status:
                self.conn.execute("UPDATE almanac.trip SET status=%s, checked_at=CASE WHEN %s THEN now() END, approved_by=%s, asked_by=%s, live=%s AND parent IS NULL AND COALESCE(open_until >= current_date, false), updated_at=now() "
                                  "WHERE id=%s", (status, status == "approved", whose, by if whose else None, live and status == "approved", tid))
            if action == "reopen":  # an open proposal again, which the next update may correct or drop
                self.conn.execute("UPDATE almanac.trip SET title=NULL, description=NULL WHERE id=%s AND NOT typed", (tid,))
        return True

    def album_owner(self, tid: str, members, by: UUID | None) -> UUID | None:
        """In whose name an album is made: by the rule of this server, among the people on the trip who have a key. All the others can change
        it in Immich and here. Somebody who was not on the trip and asks for its album gets it in their own name."""
        return self._owners([tid], members, by)[tid]

    def _album_owners(self, trips: list[str], members, by: UUID | None) -> dict[str, str]:
        """Whose the album of each would be if this person asked for it."""
        return {t: str(o) for t, o in self._owners(trips, members, by).items()}

    def _owners(self, trips: list[str], members, by: UUID | None) -> dict[str, UUID | None]:
        if not trips or by is not None and by not in members:
            return dict.fromkeys(trips, by)
        rule = self.settings.album_owner
        if rule not in ("most", "taken", "asked") and rule not in map(str, members):  # the chosen person was not on this trip
            rule = self.settings.album_else
        which = "" if rule == "taken" else "AND short AND (chosen IS NOT NULL OR value IS NULL)"
        if rule == "asked" and by is not None:
            return dict.fromkeys(trips, by)
        photos = self.conn.execute(f"SELECT trip_id, asset_id FROM almanac.trip_asset WHERE trip_id = ANY(%s) {which}", (list(trips),)).fetchall()
        whose, n = self.db.owner_of(list({a for _, a in photos})), defaultdict(Counter)
        for t, a in photos:
            if a in whose:
                n[t][whose[a]] += 1
        order = {t: sorted(members, key=lambda m: (str(m) != rule, -n[t][m], m != by, str(m))) for t in trips}
        row = self.conn.execute("SELECT about->'albums' FROM almanac.alive WHERE name='worker'").fetchone()
        can = {*(row and row[0] or ()), *(str(u) for u, in self.conn.execute("SELECT user_id FROM almanac.immich_key"))}
        return {t: next((m for m in some if str(m) in can), some[0]) for t, some in order.items()}

    def _wait(self, tid: str) -> str | None:
        """Why an album is not in Immich yet, or "" while it is simply being made."""
        row = self.conn.execute("SELECT COALESCE(last_error,'') FROM almanac.job WHERE kind='publish' AND state <> 'done' AND payload->>'trip'=%s ORDER BY id DESC LIMIT 1", (tid,)).fetchone()
        return row and row[0]

    def _made(self, tid: str, viewer: UUID | None) -> str | None:
        """Its album in Immich, if it is still there and this person can open it."""
        row = self.conn.execute("SELECT target->>'album_id' FROM almanac.change WHERE op='create_album' AND status='applied' AND target->>'trip'=%s ORDER BY id DESC LIMIT 1", (tid,)).fetchone()
        return row[0] if row and row[0] and (viewer is None or self.db.opens(viewer, row[0])) else None

    def recheck(self, user: UUID) -> None:
        """For approved trips whose album is not made yet: is everything still shared with everyone? The worker makes an
        album only soon after this, because it cannot look at Immich's sharing itself."""
        score.recheck(self, user)
        due = self.conn.execute("SELECT id, members, approved_by FROM almanac.trip WHERE (%s = ANY(members) OR approved_by=%s) AND (status='approved' OR status='published' "
                                "AND EXISTS (SELECT 1 FROM almanac.job j WHERE j.kind='publish' AND j.state='queued' AND j.payload->>'trip'=trip.id AND j.payload ? 'update')) "
                                "AND (checked_at IS NULL OR checked_at < now() - interval '2 minutes')", (user, user)).fetchall()
        groups = {g.members for g in self.groups_of(user)} if due else set()
        for tid, members, by in due:
            with self.conn.transaction():
                guest_out = by is not None and by not in members and not self.open_to(by, tid)  # their yes ends; the owner's photos stay
                hidden = self.unseen(tid, members)
                self.conn.execute("DELETE FROM almanac.trip_asset WHERE trip_id=%s AND asset_id = ANY(%s)", (tid, hidden))
                left = self.conn.execute("SELECT count(*) FROM almanac.trip_asset WHERE trip_id=%s", (tid,)).fetchone()[0]
                still = tuple(sorted(members)) in groups and left > 0 and not guest_out
                if still:  # an album that is there already is only changed while everybody still shares
                    self.conn.execute("UPDATE almanac.trip SET checked_at=now() WHERE id=%s AND status='published'", (tid,))
                self.conn.execute("UPDATE almanac.trip SET checked_at=now(), status=CASE WHEN %s THEN status ELSE 'proposed' END, "
                                  "approved_by=CASE WHEN %s THEN approved_by END WHERE id=%s AND status='approved'", (still, still, tid))

    def open_to(self, user: UUID, tid: str) -> bool:
        """Whether somebody who was not on this trip may see it: they can open every photo of it, those of its moments that the
        album leaves out too. Without any photo there is nothing to go by, so no."""
        return tid in self.opened_to(user, [tid])

    def opened_to(self, user: UUID, trips: list[str]) -> set[str]:
        moments, photos = defaultdict(set), defaultdict(set)
        for t, m in self.conn.execute("SELECT x.trip_id, x.moment_id FROM almanac.trip_moment x JOIN almanac.moment m ON m.id = x.moment_id JOIN almanac.trip t ON t.id = x.trip_id WHERE x.trip_id = ANY(%s) AND m.owner_id = ANY(t.members) AND EXISTS "
                                      "(SELECT 1 FROM almanac.moment_asset a WHERE a.moment_id = x.moment_id AND a.left_out IS NULL)", (list(trips),)):
            moments[t].add(m)
        for t, a in self.conn.execute("SELECT trip_id, asset_id FROM almanac.trip_asset WHERE trip_id = ANY(%s)", (list(trips),)):
            photos[t].add(a)
        seen = self.db.visible_to(user, sorted(set().union(*photos.values()))) if photos else set()
        could = [t for t in photos if photos[t] <= seen]
        fine = self.viewable(user, sorted(set().union(*(moments[t] for t in could)))) if could else set()
        return {t for t in could if moments[t] <= fine}

    def unseen(self, tid: str, members, without=()) -> list[UUID]:
        """Photos of a proposal that some member cannot see in Immich now. without: albums that do not count."""
        ids = [r[0] for r in self.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (tid,))]
        return sorted({a for m in members for a in set(ids) - self.db.visible_to(m, ids, without)})
