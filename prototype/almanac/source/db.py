"""Read-only Immich database access. All SQL that touches Immich tables for reading lives here."""
from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

import numpy as np
import psycopg
from psycopg.rows import class_row

from almanac.lines import Lines
from almanac.similarity import raw

SUPPORTED_VERSIONS = frozenset({"4.0.0", "4.0.1"})


class UnsupportedImmichVersion(RuntimeError):
    pass


@dataclass(frozen=True)
class Asset:
    id: UUID
    owner_id: UUID
    type: str
    taken_at: datetime
    checksum: bytes
    visibility: str
    stack_id: UUID | None
    rating: int | None
    latitude: float | None
    longitude: float | None
    city: str | None
    country: str | None
    camera: str | None
    preview_path: str | None


_ASSETS = """
SELECT a.id, a."ownerId" AS owner_id, a.type, a."localDateTime" AS taken_at, a.checksum,
       a.visibility::text AS visibility, a."stackId" AS stack_id, e.rating,
       e.latitude, e.longitude, e.city, e.country,
       NULLIF(concat_ws(' ', e.make, e.model), '') AS camera,
       f.path AS preview_path
FROM public.asset a
LEFT JOIN public.asset_exif e ON e."assetId" = a.id
LEFT JOIN public.asset_file f
       ON f."assetId" = a.id AND f.type = 'preview' AND NOT f."isEdited"
WHERE a."ownerId" = %(owner)s
  AND a."deletedAt" IS NULL
  AND a.visibility IN ('timeline', 'archive')
  AND a."localDateTime" >= %(since)s
  AND (%(after_at)s::timestamptz IS NULL
       OR (a."localDateTime", a.id) > (%(after_at)s::timestamptz, %(after_id)s::uuid))
ORDER BY a."localDateTime", a.id
LIMIT %(limit)s
"""


LIBRARY = ("id", "owner", "when", "lat", "lon", "city", "state", "country", "file", "make", "camera",
           "checksum", "preview", "spare", "stacked", "liked", "utc", "filetime", "folder_year", "redated")
_LIBRARY = """
SELECT a.id::text, a."ownerId"::text, extract(epoch FROM a."localDateTime")::float8, e.latitude, e.longitude,
       e.city, e.state, e.country, a."originalFileName", COALESCE(e.make, ''),
       CASE WHEN e.model ILIKE e.make || '%%' THEN e.model ELSE NULLIF(concat_ws(' ', e.make, e.model), '') END, encode(a.checksum, 'hex'),
       (SELECT f.path FROM public.asset_file f WHERE f."assetId" = a.id AND f.type = 'preview'
        ORDER BY f."isEdited" DESC LIMIT 1),
       a."stackId" IS NOT NULL AND s."primaryAssetId" <> a.id, a."stackId" IS NOT NULL,
       a."isFavorite"::int * 10 + COALESCE(e.rating, 0), extract(epoch FROM a."fileCreatedAt")::float8,
       abs(extract(epoch FROM e."dateTimeOriginal" - a."fileModifiedAt")) < 2,
       substring(a."originalPath" FROM 'Photos from ((?:19|20)[0-9]{2})/')::int,
       COALESCE(e."modifyDate" > a."localDateTime" + interval '1 year', false)
FROM public.asset a LEFT JOIN public.asset_exif e ON e."assetId" = a.id
LEFT JOIN public.stack s ON s.id = a."stackId"
"""


def _numbers(vector: bytes) -> np.ndarray:
    """A vector as pgvector sends it: how many, two bytes of nothing, then the numbers, of four bytes each or (halfvec) two. Read as a whole."""
    many = int.from_bytes(vector[:2], "big")
    return np.frombuffer(vector, ">f4" if len(vector) - 4 == 4 * many else ">f2", count=many, offset=4).astype(np.float32)


class ImmichDB:
    def __init__(self, dsn: str, many: bool = False):
        """many: several may ask at once, each with a turn of their own; see almanac.lines."""
        self._read = threading.local()
        self.conn = Lines(dsn, configure=self._only_read) if many else psycopg.connect(dsn, autocommit=True)
        if not many:
            self._only_read(self.conn)

    @staticmethod
    def _only_read(conn) -> None:
        """Belt and braces: deploy/roles.sql also gives this role no write grants."""
        conn.execute("SET default_transaction_read_only = on")

    # What is lent (almanac.lend): (id, name, with whom, whose, photos, its album in Immich, whether that was seen here). Counts like a shared
    # album until Immich's own tables show that album; from then on only they do, also when it is deleted there.
    lent = staticmethod(lambda: [])
    settle = staticmethod(lambda here, gone: None)

    # Who is on a photo by the word of a person (almanac.tagged): (photo, owner, person, face or None, name, whether only Almanac knows them).
    tags = staticmethod(lambda: [])
    unsaid = staticmethod(lambda: ([], [], []))  # faces and people in Immich that only others gave a name, see almanac.known

    @contextmanager
    def once(self):
        """While a library is sorted, what takes long to read is read once: faces with names, cameras' settings, albums. All steps then also see the
        same. Whoever gets it must not change it."""
        if getattr(self._read, "all", None) is not None:
            yield
            return
        self._read.all = {}
        try:
            yield
        finally:
            self._read.all = None

    def kept(self, key: tuple, ask):
        kept = getattr(self._read, "all", None)
        if kept is None:
            return ask()
        if key not in kept:
            kept[key] = ask()
        return kept[key]

    def _lent(self) -> list[tuple]:
        memo = getattr(self.conn, "memo", None)
        if memo is None:
            return self.kept(("lent",), self._lent_now)
        if "lent" not in memo:
            memo["lent"] = self._lent_now()
        return memo["lent"]

    def _lent_now(self) -> list[tuple]:
        rows = self.lent()
        there = {r[0] for r in self.conn.execute("SELECT id FROM public.album WHERE id = ANY(%s)", ([r[5] for r in rows if r[5]],))} if any(r[5] for r in rows) else set()
        here, gone = [r[0] for r in rows if r[5] in there and not r[6]], [r[0] for r in rows if r[6] and r[5] not in there]
        if here or gone:
            self.settle(here, gone)
        return [r for r in rows if r[5] not in there and not r[6]]

    def admins(self) -> set[UUID]:
        return {u for u, in self.conn.execute('SELECT id FROM public."user" WHERE "isAdmin" AND "deletedAt" IS NULL')}

    def is_admin(self, user: UUID) -> bool:
        return bool(self.conn.execute('SELECT 1 FROM public."user" WHERE id=%s AND "isAdmin" AND "deletedAt" IS NULL', (user,)).fetchone())

    def close(self) -> None:
        self.conn.close()

    def version(self) -> str:
        row = self.conn.execute(
            'SELECT version FROM public.version_history ORDER BY "createdAt" DESC LIMIT 1'
        ).fetchone()
        if row is None:
            raise UnsupportedImmichVersion("no version recorded")
        return row[0]

    def require_supported_version(self) -> str:
        version = self.version()
        if version not in SUPPORTED_VERSIONS:
            raise UnsupportedImmichVersion(f"Immich {version} has not been tested")
        return version

    def owners(self) -> list[UUID]:
        rows = self.conn.execute('SELECT id FROM public."user" WHERE "deletedAt" IS NULL ORDER BY id')
        return [r[0] for r in rows]

    def assets(self, owner: UUID, since: date, page: int = 2000) -> Iterator[Asset]:
        after_at, after_id = None, None
        while True:
            with self.conn.cursor(row_factory=class_row(Asset)) as cur:
                rows = cur.execute(_ASSETS, {"owner": owner, "since": since, "after_at": after_at,
                                             "after_id": after_id, "limit": page}).fetchall()
            yield from rows
            if len(rows) < page:
                return
            after_at, after_id = rows[-1].taken_at, rows[-1].id

    def user_names(self) -> dict[UUID, str]:
        return dict(self.conn.execute('SELECT id, name FROM public."user" WHERE "deletedAt" IS NULL').fetchall())

    def library(self, owner: UUID, since: date) -> list[tuple]:
        """Every timeline photo of one person, in time order, as LIBRARY names the columns."""
        return self.conn.execute(_LIBRARY + """
            WHERE a."ownerId"=%s AND a.visibility='timeline' AND a.type='IMAGE' AND a."deletedAt" IS NULL
              AND a."localDateTime" >= %s ORDER BY a."localDateTime", a.id""", (owner, since)).fetchall()

    def versions(self, owners: list[UUID], ids: list[UUID], since: date) -> list[list[str]]:
        """Every shot saved as RAW and as a finished picture that one of these photos is of, as Photos.shots has them, without reading whole libraries."""
        name, out = "split_part(split_part(lower(a.\"originalFileName\"), '.', 1), '~', 1)", []
        rows = self.conn.execute(f"""SELECT a."ownerId", a.id::text, a."originalFileName", extract(epoch FROM a."localDateTime")::float8 FROM public.asset a
            WHERE a."ownerId" = ANY(%s) AND a.visibility='timeline' AND a.type='IMAGE' AND a."deletedAt" IS NULL AND a."localDateTime" >= %s
              AND {name} IN (SELECT {name} FROM public.asset a WHERE a.id = ANY(%s) AND a."ownerId" = ANY(%s)) ORDER BY a."localDateTime", a.id""", (owners, since, ids, owners)).fetchall()
        for o in owners:
            some = [r for r in rows if r[0] == o]
            out += raw.shots([r[1] for r in some], [r[2] for r in some], [r[3] for r in some], [0] * len(some))
        return out

    def on_days(self, owners: list[UUID], first: date, last: date) -> list[UUID]:
        """The timeline photos these people took on these days, as Immich has them this minute."""
        return [a for a, in self.conn.execute("""SELECT a.id FROM public.asset a WHERE a."ownerId" = ANY(%s) AND a.visibility='timeline' AND a.type='IMAGE' AND a."deletedAt" IS NULL
            AND a."localDateTime" >= %s AND a."localDateTime" < %s ORDER BY a."localDateTime", a.id""", (owners, first, last + timedelta(days=1)))]

    def arrived(self, owner: UUID, since: date) -> list[tuple]:
        """What came into this library within a day, and what was taken on the same days: (photo, file, when, liked, stacked, whether it is
        new). Only what has a preview: Immich makes it after it read the file, and before that the time of a photo can still change."""
        return self.conn.execute("""
            SELECT a.id::text, a."originalFileName", extract(epoch FROM a."localDateTime")::float8, a."isFavorite"::int, a."stackId" IS NOT NULL, a."createdAt" > now() - interval '1 day'
            FROM public.asset a WHERE a."ownerId"=%(o)s AND EXISTS (SELECT 1 FROM public.asset_file f WHERE f."assetId" = a.id AND f.type='preview') AND a.visibility='timeline' AND a.type='IMAGE' AND a."deletedAt" IS NULL AND a."localDateTime" >= %(since)s
              AND (a."localDateTime" AT TIME ZONE 'UTC')::date = ANY(ARRAY(SELECT DISTINCT (n."localDateTime" AT TIME ZONE 'UTC')::date FROM public.asset n
                                                                            WHERE n."ownerId"=%(o)s AND n."createdAt" > now() - interval '1 day'))
            ORDER BY a."localDateTime", a.id""", {"o": owner, "since": since}).fetchall()

    def changed(self) -> tuple:
        """Changes soon after anything here did that decides what somebody sees."""
        return self.counted("user", "partner", "album", "album_user", "album_asset", "asset", "asset_exif", "asset_face", "person", "stack", "shared_link")

    def stamp(self, owner: UUID) -> tuple:
        """Changes when a photo comes into this library, leaves it or is changed."""
        return self.conn.execute("""SELECT count(*), max("updateId"::text) FROM public.asset WHERE "ownerId"=%s AND "deletedAt" IS NULL""", (owner,)).fetchone()

    def album_photos(self, albums: list[UUID], since: date) -> list[tuple]:
        """Photos in these albums, whoever owns them. Locked and hidden ones never."""
        return self.conn.execute(_LIBRARY + """
            WHERE (a.id IN (SELECT "assetId" FROM public.album_asset WHERE "albumId" = ANY(%s)) OR a.id = ANY(%s))
              AND a.visibility IN ('timeline','archive') AND a.type='IMAGE' AND a."deletedAt" IS NULL
              AND a."localDateTime" >= %s ORDER BY a."localDateTime", a.id""", (albums, [p for r in self._lent() if r[0] in albums for p in r[4]], since)).fetchall()

    def vectors(self, owner: UUID, since: date) -> Iterator[tuple[str, np.ndarray]]:
        """Immich's own CLIP vectors, streamed."""
        with self.conn.transaction(), self.conn.cursor(name="vectors", binary=True) as cur:
            cur.itersize = 5000
            cur.execute("""SELECT a.id::text, s.embedding FROM public.asset a
                JOIN public.smart_search s ON s."assetId" = a.id
                WHERE a."ownerId"=%s AND a.visibility='timeline' AND a.type='IMAGE' AND a."deletedAt" IS NULL
                  AND a."localDateTime" >= %s""", (owner, since))
            for i, v in cur:
                yield i, _numbers(v)

    def vectors_of(self, ids: list[UUID]) -> dict[str, np.ndarray]:
        with self.conn.cursor(binary=True) as cur:
            return {i: _numbers(v) for i, v in cur.execute('SELECT "assetId"::text, embedding FROM public.smart_search WHERE "assetId" = ANY(%s)', (ids,))}

    def sharing_since(self) -> dict[tuple[UUID, UUID], date]:
        """{(who shares, with whom): since when}"""
        return {(a, b): d for a, b, d in self.conn.execute('SELECT "sharedById", "sharedWithId", "createdAt"::date FROM public.partner WHERE "inTimeline"')}

    def partners(self) -> list[tuple[UUID, UUID]]:
        """(who shares, with whom), only where the receiver shows the photos in their own timeline."""
        return self.conn.execute("""SELECT p."sharedById", p."sharedWithId" FROM public.partner p
            JOIN public."user" a ON a.id = p."sharedById" AND a."deletedAt" IS NULL
            JOIN public."user" b ON b.id = p."sharedWithId" AND b."deletedAt" IS NULL
            WHERE p."inTimeline" ORDER BY 1, 2""").fetchall()

    def albums(self) -> list[tuple[UUID, str, list[UUID], list[UUID]]]:
        return self.kept(("albums",), self._albums)

    def _albums(self) -> list[tuple[UUID, str, list[UUID], list[UUID]]]:
        """(album, name, members, owners of the photos in it)"""
        return self.conn.execute("""SELECT a.id, a."albumName",
              ARRAY(SELECT "userId" FROM public.album_user u WHERE u."albumId" = a.id ORDER BY 1),
              ARRAY(SELECT DISTINCT s."ownerId" FROM public.album_asset x JOIN public.asset s ON s.id = x."assetId"
                    WHERE x."albumId" = a.id AND s."deletedAt" IS NULL ORDER BY 1)
            FROM public.album a WHERE a."deletedAt" IS NULL ORDER BY a.id""").fetchall() + [(i, name, sorted({*who, o}), [o]) for i, name, who, o, *_ in self._lent()]

    def albums_with(self, photos: list[UUID]) -> dict[UUID, tuple[int, int]]:
        """{album: (how many of these photos are in it, how many it has)}"""
        return {a: (n, of) for a, n, of in self.conn.execute("""SELECT x."albumId", count(*), (SELECT count(*) FROM public.album_asset y WHERE y."albumId" = x."albumId")
            FROM public.album_asset x WHERE x."assetId" = ANY(%s) GROUP BY 1""", (photos,))}

    def photos_in(self, albums) -> dict[UUID, set[str]]:
        """{album: its photos}, whoever owns them."""
        if getattr(self._read, "all", None) is None:
            return self._photos_in(list(albums))
        every = self.kept(("photos in",), lambda: self._photos_in(None))
        return {a: every.get(a, set()) for a in albums}

    def _photos_in(self, albums: list[UUID] | None) -> dict[UUID, set[str]]:
        out = {a: set(x) for a, x in self.conn.execute('SELECT "albumId", array_agg("assetId"::text) FROM public.album_asset WHERE %s::uuid[] IS NULL OR "albumId" = ANY(%s) GROUP BY 1', (albums, albums))}
        for i, _, _, _, photos, *_ in self._lent():
            if albums is None or i in albums:
                out[i] = out.get(i, set()) | set(map(str, photos))
        return out if albums is None else {a: out.get(a, set()) for a in albums}

    def album_members_of(self, album: UUID) -> set[str]:
        return self.photos_in([album])[album]

    # {person: the name that counts for them} in one library, or in all: see almanac.people. Stands above what Immich has.
    called = staticmethod(lambda owner=None: {})

    def people(self, owner: UUID, own: bool = False) -> list[tuple[str, str, int, str]]:
        """(person, name or '', photos, small face picture) for everyone recognised in one person's photos. own: only names they gave in Immich."""
        said = {} if own else {str(p): n for p, n in self.called(owner).items()}
        return [(p, said.get(p, name), n, pic) for p, name, n, pic in self.conn.execute("""SELECT p."personGroupId"::text, p.name, count(DISTINCT f."assetId"), p."thumbnailPath"
            FROM public.person p JOIN public.asset_face f ON f."personGroupId" = p."personGroupId" AND f."ownerId" = p."ownerId"
            WHERE p."ownerId"=%s AND NOT p."isHidden" AND f."deletedAt" IS NULL AND f."assetDeletedAt" IS NULL AND f."isVisible"
              AND f."assetVisibility"='timeline' GROUP BY 1, 2, 4 ORDER BY 3 DESC""", (owner,)).fetchall()]

    def person_names(self, people: list[UUID]) -> dict[tuple[UUID, UUID], str]:
        some = set(people)
        return {(o, p): n for _, o, p, _, n, new in self.tags() if new and p in some} | {(o, p): n for o, p, n in self.conn.execute(
            """SELECT "ownerId", "personGroupId", name FROM public.person WHERE "personGroupId" = ANY(%s) AND name <> '' AND NOT "isHidden\"""", (people,))}

    def in_library(self, owner: UUID, people: list[UUID]) -> dict[UUID, int]:
        """{person: faces} of those that are in this library."""
        return dict(self.conn.execute("""SELECT p."personGroupId", (SELECT count(*) FROM public.asset_face f WHERE f."personGroupId" = p."personGroupId" AND f."ownerId" = p."ownerId" AND f."deletedAt" IS NULL)
            FROM public.person p WHERE p."ownerId"=%s AND p."personGroupId" = ANY(%s::uuid[]) AND NOT p."isHidden" """, (owner, people)).fetchall())

    def persons_changed(self) -> dict[tuple[UUID, UUID], datetime]:
        return {(o, p): at for o, p, at in self.conn.execute("""SELECT "ownerId", "personGroupId", "updatedAt" FROM public.person WHERE name <> ''""")}

    def average_faces(self, least: int) -> list[tuple[UUID, UUID, str, int, np.ndarray]]:
        """(owner, person, name or '', faces, the average of Immich's face vectors) of everybody seen at least so often. As numbers in
        a row: a list of Python's own takes thirteen times the memory, and a server knows thousands of faces."""
        with self.conn.cursor(binary=True) as cur:
            return [(*r, _numbers(v)) for *r, v in cur.execute("""SELECT p."ownerId", p."personGroupId", p.name, count(*), avg(s.embedding)
            FROM public.person p JOIN public.asset_face f ON f."personGroupId" = p."personGroupId" AND f."ownerId" = p."ownerId" JOIN public.face_search s ON s."faceId" = f.id
            WHERE NOT p."isHidden" AND f."deletedAt" IS NULL AND f."assetDeletedAt" IS NULL AND f."isVisible" AND f."assetVisibility" = 'timeline'
            GROUP BY 1, 2, 3 HAVING count(*) >= %s ORDER BY 1, 2""", (least,))]

    def named_looks(self, more: list[UUID], others: bool = True) -> list[tuple]:
        """(owner, person, name or '', faces, average face, small picture) of these, and, with others, of everybody with a name in Immich."""
        if not more and not others:
            return []
        return self.conn.execute("""SELECT p."ownerId", p."personGroupId", p.name, count(*), avg(s.embedding)::real[], p."thumbnailPath"
            FROM public.person p JOIN public.asset_face f ON f."personGroupId" = p."personGroupId" AND f."ownerId" = p."ownerId" JOIN public.face_search s ON s."faceId" = f.id
            WHERE (p."personGroupId" = ANY(%s) OR %s AND p.name <> '') AND f."deletedAt" IS NULL AND f."isVisible" GROUP BY 1, 2, 3, 6""", (more, others)).fetchall()

    def persons(self, people: list[UUID]) -> dict[tuple[UUID, UUID], str]:
        """{(owner, person): name or ''} for those of these whom Immich still has."""
        return {(o, p): n for o, p, n in self.conn.execute('SELECT "ownerId", "personGroupId", name FROM public.person WHERE "personGroupId" = ANY(%s)', (people,))}

    def faces_on(self, photos: list) -> list[tuple[UUID, UUID, UUID]]:
        """(photo, its owner, person) for every visible face of somebody Immich tells apart, also one without a name, and whom somebody tagged."""
        found = self.conn.execute("""SELECT DISTINCT f."assetId", f."ownerId", f."personGroupId" FROM public.asset_face f JOIN public.person p ON p."personGroupId" = f."personGroupId" AND p."ownerId" = f."ownerId"
            WHERE f."assetId" = ANY(%s::uuid[]) AND f."deletedAt" IS NULL AND f."isVisible" AND NOT p."isHidden" """, (photos,)).fetchall()
        some, had = {UUID(str(a)) for a in photos}, set(found)
        return found + [t[:3] for t in self.tags() if t[0] in some and t[:3] not in had]

    def photos_with(self, faces: list[tuple[UUID, UUID]]) -> list[tuple[UUID, UUID, UUID]]:
        """(photo, owner, person) of every photo these (owner, person) are recognised or tagged in."""
        some, had = set(faces), set(found := self.conn.execute("""SELECT DISTINCT f."assetId", f."ownerId", f."personGroupId" FROM unnest(%s::uuid[], %s::uuid[]) AS x(o, p) JOIN public.asset_face f ON f."personGroupId" = x.p AND f."ownerId" = x.o
            WHERE f."deletedAt" IS NULL AND f."isVisible" """, ([o for o, _ in faces], [p for _, p in faces])).fetchall())
        return found + [t[:3] for t in self.tags() if t[1:3] in some and t[:3] not in had]

    _FACE = """SELECT f.id, f."assetId", f."ownerId", f."personGroupId", f."boundingBoxX1"::float8 / f."imageWidth", f."boundingBoxY1"::float8 / f."imageHeight", f."boundingBoxX2"::float8 / f."imageWidth",
        f."boundingBoxY2"::float8 / f."imageHeight", {} FROM public.asset_face f JOIN public.asset a ON a.id = f."assetId" AND a."deletedAt" IS NULL LEFT JOIN public.face_search s ON s."faceId" = f.id
        LEFT JOIN public.person p ON p."personGroupId" = f."personGroupId" AND p."ownerId" = f."ownerId"
        WHERE f."deletedAt" IS NULL AND f."isVisible" AND f."imageWidth" > 0 AND f."imageHeight" > 0 AND NOT COALESCE(p."isHidden", false) AND """

    def single_faces(self, faces: list[UUID]) -> list[tuple]:
        """(face, photo, its owner, person or None, left, top, right, bottom from 0 to 1, how it looks or None)."""
        return self.conn.execute(self._FACE.format("s.embedding::real[]") + "f.id = ANY(%s)", (faces,)).fetchall() if faces else []

    def faces_in(self, photo: UUID) -> list[tuple]:
        """The same without the look, of every face on one photo."""
        return self.conn.execute(self._FACE.format("NULL") + 'f."assetId" = %s ORDER BY f."boundingBoxX1", f.id', (photo,)).fetchall()

    def loose_faces(self, photos: list) -> list[tuple]:
        """The same with the look, of every face of which Immich made no person: it wants to see one in several photos first."""
        return self.conn.execute(self._FACE.format("s.embedding::real[]") + 'f."assetId" = ANY(%s::uuid[]) AND f."personGroupId" IS NULL AND s."faceId" IS NOT NULL ORDER BY f."assetId", f.id', (photos,)).fetchall()

    def face_ids(self, photos: list, faces: list[tuple[UUID, UUID]]) -> dict[UUID, UUID]:
        """{photo: which face on it is one of these (owner, person)}."""
        some = set(faces)
        return {t[0]: t[3] for t in self.tags() if t[1:3] in some and t[3]} | dict(self.conn.execute("""SELECT f."assetId", f.id FROM unnest(%s::uuid[], %s::uuid[]) AS x(o, p) JOIN public.asset_face f ON f."personGroupId" = x.p AND f."ownerId" = x.o
            WHERE f."assetId" = ANY(%s::uuid[]) AND f."deletedAt" IS NULL AND f."isVisible" """, ([o for o, _ in faces], [p for _, p in faces], photos)).fetchall())

    def largest_faces(self, owner: UUID, person: UUID) -> list[tuple]:
        """(photo, left, top, right, bottom) from 0 to 1, of the largest faces of somebody."""
        return self.conn.execute("""SELECT f."assetId", f."boundingBoxX1"::float8 / f."imageWidth", f."boundingBoxY1"::float8 / f."imageHeight", f."boundingBoxX2"::float8 / f."imageWidth", f."boundingBoxY2"::float8 / f."imageHeight"
            FROM public.asset_face f JOIN public.asset a ON a.id = f."assetId" WHERE f."ownerId"=%s AND f."personGroupId"=%s AND f."deletedAt" IS NULL AND f."isVisible" AND f."imageWidth" > 0 AND f."imageHeight" > 0
              AND a."deletedAt" IS NULL AND a.visibility='timeline' ORDER BY (f."boundingBoxX2" - f."boundingBoxX1")::float8 * (f."boundingBoxY2" - f."boundingBoxY1") / f."imageWidth" / f."imageHeight" DESC LIMIT 5""", (owner, person)).fetchall()

    def face_picture(self, owner: UUID, person: UUID) -> str | None:
        row = self.conn.execute("""SELECT "thumbnailPath" FROM public.person WHERE "ownerId"=%s AND "personGroupId"=%s AND NOT "isHidden\"""", (owner, person)).fetchone()
        return row and row[0]

    def photos_of(self, owner: UUID, person: UUID, most: int) -> list[UUID]:
        """Some of one person's own photos of somebody, spread over the years."""
        rows = [r[0] for r in self.conn.execute("""SELECT a.id FROM public.asset a WHERE a."ownerId"=%s AND a."deletedAt" IS NULL AND a.visibility='timeline' AND a.type='IMAGE' AND EXISTS (SELECT 1 FROM public.asset_face f
            WHERE f."assetId" = a.id AND f."personGroupId"=%s AND f."deletedAt" IS NULL AND f."isVisible") ORDER BY a."localDateTime", a.id""", (owner, person))]
        return rows if len(rows) <= most else [rows[i * (len(rows) - 1) // (most - 1)] for i in range(most)]

    def first_seen(self, owner: UUID) -> dict[str, str]:
        """{person: month of the first photo of them}, "2019-07", from photos that name their camera (a copy without one often has the day it was copied): the second day counts, as one alone may be a mistake."""
        return dict(self.conn.execute("""SELECT person, to_char(COALESCE((array_agg(d ORDER BY d))[2], min(d)), 'YYYY-MM') FROM (
            SELECT DISTINCT f."personGroupId"::text AS person, a."localDateTime"::date AS d FROM public.asset_face f JOIN public.asset a ON a.id = f."assetId" JOIN public.asset_exif e ON e."assetId" = a.id
            WHERE f."ownerId"=%s AND f."deletedAt" IS NULL AND f."isVisible" AND a."deletedAt" IS NULL AND a.visibility='timeline' AND e.make <> '') x GROUP BY 1""", (owner,)).fetchall())

    def names_of(self, people: set[str]) -> dict[str, set[str]]:
        """{person: the names given to them, in lower case}"""
        out: dict[str, set[str]] = {p: set() for p in people}
        for p, n in [*self.called().items(), *self.conn.execute('SELECT "personGroupId", name FROM public.person WHERE "personGroupId" = ANY(%s::uuid[]) AND name <> \'\'', (sorted(people),))] if people else ():
            if str(p) in out:
                out[str(p)].add(n.casefold())
        return out

    def named_faces(self, owner: UUID, since: date, said: dict | None = None) -> list[tuple[str, str, str]]:
        return self._named_faces(owner, since, said) if said is not None else self.kept(("named", owner, since), lambda: self._named_faces(owner, since))

    def _named_faces(self, owner: UUID, since: date, said: dict | None = None) -> list[tuple[str, str, str]]:
        """(photo, person, name) for everybody who has a name here, and with the names that count for all also whom somebody tagged. said: other names instead."""
        tags = {(t[0], t[2]): t[4] for t in self.tags() if t[4]} if said is None else {}
        if tags:
            here = {r[0] for r in self.conn.execute('SELECT id FROM public.asset WHERE id = ANY(%s) AND "ownerId"=%s AND "localDateTime" >= %s', ([a for a, _ in tags], owner, since))}
        faces, people, names = self.unsaid() if said is not None else ([], [], [])  # only what the owner said
        said = self.called(owner) if said is None else said
        found = self.conn.execute("""SELECT f."assetId"::text, p."personGroupId"::text, COALESCE(s.name, p.name)
            FROM public.asset_face f JOIN public.person p ON p."personGroupId" = f."personGroupId" AND p."ownerId" = f."ownerId"
            JOIN public.asset a ON a.id = f."assetId" LEFT JOIN unnest(%s::uuid[], %s::text[]) AS s(person, name) ON s.person = p."personGroupId"
            WHERE f."ownerId"=%s AND COALESCE(s.name, p.name) <> '' AND NOT p."isHidden" AND f."deletedAt" IS NULL AND f."isVisible"
              AND a."localDateTime" >= %s AND NOT (f.id = ANY(%s::uuid[]) OR s.name IS NULL AND EXISTS (SELECT 1 FROM unnest(%s::uuid[], %s::text[]) AS x(person, name) WHERE (x.person, x.name) = (p."personGroupId", p.name)))""",
            (list(said), list(said.values()), owner, since, faces, people, names)).fetchall()
        return found + sorted({(str(a), str(p), n) for (a, p), n in tags.items() if a in here} - set(found)) if tags else found

    def faces(self, owner: UUID, since: date) -> list[tuple[str, str | None]]:
        """(photo, person name or None) for every visible face."""
        said = self.called(owner)
        return self.conn.execute("""SELECT f."assetId"::text, NULLIF(COALESCE(s.name, p.name), '')
            FROM public.asset_face f JOIN public.asset a ON a.id = f."assetId"
            LEFT JOIN public.person p ON p."personGroupId" = f."personGroupId" AND p."ownerId" = f."ownerId"
            LEFT JOIN unnest(%s::uuid[], %s::text[]) AS s(person, name) ON s.person = f."personGroupId"
            WHERE f."ownerId"=%s AND f."deletedAt" IS NULL AND f."isVisible" AND a."deletedAt" IS NULL
              AND a.visibility='timeline' AND a.type='IMAGE' AND a."localDateTime" >= %s""", (list(said), list(said.values()), owner, since)).fetchall()

    def text_lengths(self, owner: UUID, since: date) -> dict[str, int]:
        """{photo: characters Immich read in it}. Only the amount leaves the database, never the text."""
        return dict(self.conn.execute("""SELECT o."assetId"::text, sum(length(o.text))::int FROM public.asset_ocr o
            JOIN public.asset a ON a.id = o."assetId" WHERE a."ownerId"=%s AND o."isVisible" AND a."localDateTime" >= %s
            GROUP BY 1""", (owner, since)).fetchall())

    def thumbnails(self, ids: list) -> list[str | None]:
        """Immich's 250 px copies: as large as a tile, and ten times cheaper to read than previews."""
        found = dict(self.conn.execute("""SELECT DISTINCT ON ("assetId") "assetId", path FROM public.asset_file
            WHERE "assetId" = ANY(%s::uuid[]) AND type='thumbnail' ORDER BY "assetId", "isEdited" DESC""", (ids,)).fetchall())
        return [found.get(UUID(str(i))) for i in ids]

    def previews(self, ids: list) -> list[str | None]:
        found = dict(self.conn.execute("""SELECT DISTINCT ON ("assetId") "assetId", path FROM public.asset_file
            WHERE "assetId" = ANY(%s::uuid[]) AND type='preview' ORDER BY "assetId", "isEdited" DESC""", (ids,)).fetchall())
        return [found.get(UUID(str(i))) for i in ids]

    def shots(self, ids: list) -> dict[UUID, dict]:
        """How each photo was taken: exposure, place, time in UTC and file."""
        return {r[0]: dict(zip(("iso", "f", "shutter", "lat", "lon", "utc", "path", "state"), r[1:])) for r in self.conn.execute(
            """SELECT a.id, e.iso, e."fNumber", e."exposureTime", e.latitude, e.longitude, a."fileCreatedAt", a."originalPath", e.state
            FROM public.asset a JOIN public.asset_exif e ON e."assetId" = a.id WHERE a.id = ANY(%s::uuid[])""", (ids,))}

    def count(self, owner: UUID, since: date, until: date | None = None) -> int:
        """Pictures from then on, and before the other day, whatever they show."""
        return self.conn.execute("SELECT count(*) FROM public.asset WHERE \"ownerId\"=%s AND type='IMAGE' AND \"deletedAt\" IS NULL AND \"localDateTime\" >= %s AND (%s::date IS NULL OR \"localDateTime\" < %s)", (owner, since, until, until)).fetchone()[0]

    def years(self) -> dict[UUID, dict[int, int]]:
        """Pictures of each person and year."""
        out: dict[UUID, dict[int, int]] = {}
        for owner, year, n in self.conn.execute("SELECT \"ownerId\", extract(year FROM \"localDateTime\")::int, count(*) FROM public.asset WHERE type='IMAGE' AND \"deletedAt\" IS NULL GROUP BY 1, 2 ORDER BY 2"):
            out.setdefault(owner, {})[year] = n
        return out

    def month_facts(self) -> list[tuple]:
        """(owner, month as 2024-03, photos, those with a place, with a camera)"""
        return self.conn.execute("""SELECT a."ownerId", to_char(a."localDateTime" AT TIME ZONE 'UTC', 'YYYY-MM'), count(*), count(e.latitude), count(e.make) FROM public.asset a LEFT JOIN public.asset_exif e ON e."assetId" = a.id
            WHERE a.type='IMAGE' AND a."deletedAt" IS NULL GROUP BY 1, 2""").fetchall()

    def put_away(self) -> list[tuple[UUID, str, UUID]]:
        """(owner, month, photo) of what somebody archived or locked in Immich."""
        return self.conn.execute("""SELECT "ownerId", to_char("localDateTime" AT TIME ZONE 'UTC', 'YYYY-MM'), id FROM public.asset WHERE type='IMAGE' AND "deletedAt" IS NULL AND visibility <> 'timeline'""").fetchall()

    def file_months(self, ids: list) -> list[tuple[UUID, str, str, int | None, UUID]]:
        """(owner, month Immich has, file name, year in the folder, photo) of these photos."""
        return self.conn.execute("""SELECT "ownerId", to_char("localDateTime" AT TIME ZONE 'UTC', 'YYYY-MM'), "originalFileName", substring("originalPath" FROM 'Photos from ((?:19|20)[0-9]{2})/')::int, id
            FROM public.asset WHERE type='IMAGE' AND "deletedAt" IS NULL AND id = ANY(%s::uuid[])""", (ids,)).fetchall()

    def states(self, since: date) -> dict[UUID, tuple[str, str]]:
        """{owner: (changes whenever a photo of theirs, its place, its small copy, its vector, a face on it or what Immich read in it does; the same for the people they
        named)}. One question for everybody: asked for one person after the other, it reads the same tables as often as there are people."""
        out: dict[UUID, list[str]] = {}
        for o, *x in self.conn.execute("""SELECT u.id, concat_ws(',', a.n, a.at, e.place, f.n, f.at, v.n, t.n, t.at, k.n, k.at), concat_ws(',', p.n, p.at) FROM public."user" u
            LEFT JOIN (SELECT "ownerId" o, count(*) FILTER (WHERE "deletedAt" IS NULL AND "localDateTime" >= %s) n, max("updateId"::text) at FROM public.asset GROUP BY 1) a ON a.o = u.id
            LEFT JOIN (SELECT x."ownerId" o, sum(hashtext(concat_ws(',', x.id, y.latitude, y.longitude, y.city, y.state))) place FROM public.asset_exif y JOIN public.asset x ON x.id = y."assetId" GROUP BY 1) e ON e.o = u.id
            LEFT JOIN (SELECT x."ownerId" o, count(*) n, max(y."updateId"::text) at FROM public.asset_file y JOIN public.asset x ON x.id = y."assetId" WHERE y.type='preview' GROUP BY 1) f ON f.o = u.id
            LEFT JOIN (SELECT x."ownerId" o, count(*) n FROM public.smart_search y JOIN public.asset x ON x.id = y."assetId" GROUP BY 1) v ON v.o = u.id
            LEFT JOIN (SELECT x."ownerId" o, sum(y.n) n, max(y.at) at FROM (SELECT "assetId", count(*) n, max("updateId"::text) at FROM public.asset_ocr GROUP BY 1) y JOIN public.asset x ON x.id = y."assetId" GROUP BY 1) t ON t.o = u.id
            LEFT JOIN (SELECT "ownerId" o, count(*) n, max("updateId"::text) at FROM public.asset_face GROUP BY 1) k ON k.o = u.id
            LEFT JOIN (SELECT "ownerId" o, count(*) n, max("updateId"::text) at FROM public.person GROUP BY 1) p ON p.o = u.id""", (since,)):
            out[o] = x
        return {o: (a, b) for o, (a, b) in out.items()}

    def album_states(self) -> dict[UUID, tuple[str, str]]:
        """{album: (changes whenever its name, its people or which photos are in it do; whenever one of these photos, its place, its small copy, its vector or a face on it does)},
        and what is lent as one."""
        out = {a: (x, y) for a, x, y in self.conn.execute("""SELECT a.id, concat_ws(',', a."albumName", x.n, x.at, (SELECT string_agg(u."userId"::text, ',' ORDER BY u."userId") FROM public.album_user u WHERE u."albumId" = a.id)),
              concat_ws(',', x.photo, x.place, x.vectors, x.small, x.face)
            FROM public.album a LEFT JOIN (SELECT x."albumId", count(*) n, max(x."updateId"::text) at, max(p."updateId"::text) photo, sum(hashtext(concat_ws(',', p.id, e.latitude, e.longitude, e.city, e.state))) place, count(v."assetId") vectors, max(f.at) small, max(k.at) face
              FROM public.album_asset x JOIN public.asset p ON p.id = x."assetId" LEFT JOIN public.asset_exif e ON e."assetId" = p.id LEFT JOIN public.smart_search v ON v."assetId" = p.id
              LEFT JOIN (SELECT "assetId", max("updateId"::text) at FROM public.asset_file WHERE type='preview' GROUP BY 1) f ON f."assetId" = p.id
              LEFT JOIN (SELECT "assetId", max("updateId"::text) at FROM public.asset_face GROUP BY 1) k ON k."assetId" = p.id GROUP BY 1) x ON x."albumId" = a.id WHERE a."deletedAt" IS NULL""")}
        return out | {r[0]: (",".join(sorted(map(str, r[4]))), "") for r in self._lent()}

    def counted(self, *tables: str) -> tuple:
        """Changes soon after anything in these tables did. Postgres counts that anyway, so it costs next to nothing."""
        return self.conn.execute("SELECT sum(n_tup_ins + n_tup_upd + n_tup_del) FROM pg_stat_all_tables WHERE schemaname='public' AND relname = ANY(%s)", (list(tables),)).fetchone()

    def owners_of(self, ids: list) -> set[UUID]:
        return {r[0] for r in self.conn.execute('SELECT DISTINCT "ownerId" FROM public.asset WHERE id = ANY(%s::uuid[])', (ids,))}

    def owner_of(self, ids: list) -> dict[UUID, UUID]:
        return dict(self.conn.execute('SELECT id, "ownerId" FROM public.asset WHERE id = ANY(%s::uuid[])', (ids,)).fetchall())

    def details(self, ids: list) -> dict[UUID, dict]:
        """What the camera wrote into each file, with the size as it is shown. lat, lon and utc are only for the height of the sun."""
        return {r[0]: dict(zip(("camera", "f", "shutter", "iso", "focal", "width", "height", "lat", "lon", "utc"), r[1:])) for r in self.conn.execute(
            """SELECT a.id, CASE WHEN e.model ILIKE e.make || '%%' THEN e.model ELSE NULLIF(concat_ws(' ', e.make, e.model), '') END, e."fNumber", e."exposureTime", e.iso, NULLIF(e."focalLength", 0),
                      e."exifImageWidth", e."exifImageHeight", e.latitude, e.longitude, a."fileCreatedAt"
            FROM public.asset a JOIN public.asset_exif e ON e."assetId" = a.id WHERE a.id = ANY(%s::uuid[])""", (ids,))}

    def face_boxes(self, ids: list, said: dict | None = None) -> list[tuple[UUID, str | None, float]]:
        """(photo, name or None, middle of the face from 0 at the left to 1) for every visible face. said: instead of the names that count for all;
        {} for only those the photo's owner gave in Immich."""
        faces, people, names = self.unsaid() if said is not None else ([], [], [])
        said = self.called() if said is None else said
        return self.conn.execute("""SELECT f."assetId", CASE WHEN p."isHidden" OR f.id = ANY(%s::uuid[]) OR s.name IS NULL AND EXISTS (SELECT 1 FROM unnest(%s::uuid[], %s::text[]) AS x(person, name)
                WHERE (x.person, x.name) = (p."personGroupId", p.name)) THEN NULL ELSE NULLIF(COALESCE(s.name, p.name), '') END,
              (f."boundingBoxX1" + f."boundingBoxX2") / 2.0::float8 / GREATEST(f."imageWidth", 1)
            FROM public.asset_face f JOIN public.asset a ON a.id = f."assetId" AND a."ownerId" = f."ownerId"
            LEFT JOIN public.person p ON p."personGroupId" = f."personGroupId" AND p."ownerId" = f."ownerId" LEFT JOIN unnest(%s::uuid[], %s::text[]) AS s(person, name) ON s.person = f."personGroupId"
            WHERE f."assetId" = ANY(%s::uuid[]) AND f."deletedAt" IS NULL AND f."isVisible" ORDER BY f."assetId", f."boundingBoxX1", f.id""", (faces, people, names, list(said), list(said.values()), ids)).fetchall()

    def face_frames(self, ids: list) -> list[tuple]:
        """(photo, left, top, right, bottom) from 0 to 1, for every visible face."""
        return self.conn.execute("""SELECT f."assetId", f."boundingBoxX1"::float8 / f."imageWidth", f."boundingBoxY1"::float8 / f."imageHeight",
              f."boundingBoxX2"::float8 / f."imageWidth", f."boundingBoxY2"::float8 / f."imageHeight"
            FROM public.asset_face f JOIN public.asset a ON a.id = f."assetId" AND a."ownerId" = f."ownerId"
            WHERE f."assetId" = ANY(%s::uuid[]) AND f."deletedAt" IS NULL AND f."isVisible" AND f."imageWidth" > 0 AND f."imageHeight" > 0""", (ids,)).fetchall()

    def face_counts(self, owner: UUID, only: list | None = None) -> dict[str, int]:
        """{photo: faces}. only: these photos, which is much quicker for a few."""
        if only is not None:
            return dict(self.conn.execute("""SELECT "assetId"::text, count(*) FROM public.asset_face
                WHERE "assetId" = ANY(%s::uuid[]) AND "ownerId"=%s AND "deletedAt" IS NULL AND "isVisible" GROUP BY 1""", (only, owner)).fetchall())
        return self.kept(("faces", owner), lambda: self._face_counts(owner))

    def _face_counts(self, owner: UUID) -> dict[str, int]:
        return dict(self.conn.execute("""SELECT "assetId"::text, count(*) FROM public.asset_face
            WHERE "ownerId"=%s AND "deletedAt" IS NULL AND "isVisible" GROUP BY 1""", (owner,)).fetchall())

    def shutters(self, owner: UUID, since: date, only: list | None = None) -> dict[str, str]:
        """{photo: exposure time as Immich stores it, such as 1/250 or 8}. only: these photos."""
        if only is not None:
            return dict(self.conn.execute('SELECT "assetId"::text, "exposureTime" FROM public.asset_exif WHERE "assetId" = ANY(%s::uuid[]) AND "exposureTime" IS NOT NULL', (only,)).fetchall())
        return self.kept(("shutters", owner, since), lambda: self._shutters(owner, since))

    def _shutters(self, owner: UUID, since: date) -> dict[str, str]:
        return dict(self.conn.execute("""SELECT a.id::text, e."exposureTime" FROM public.asset a JOIN public.asset_exif e ON e."assetId" = a.id
            WHERE a."ownerId"=%s AND a."localDateTime" >= %s AND e."exposureTime" IS NOT NULL""", (owner, since)).fetchall())

    def signs(self, ids: list) -> dict[UUID, list[tuple[str, float]]]:
        """Text Immich read in these photos, and how sure it was."""
        out: dict = {}
        for a, text, sure in self.conn.execute("""SELECT "assetId", text, LEAST("boxScore", "textScore") FROM public.asset_ocr
                WHERE "assetId" = ANY(%s::uuid[]) AND "isVisible" ORDER BY "assetId", "y1", "x1", id""", (ids,)):
            out.setdefault(a, []).append((text, float(sure)))
        return out

    def birthdays(self, owners) -> list[tuple[str, date]]:
        """Of people these owners named themselves."""
        return self.conn.execute("""SELECT name, "birthDate" FROM public.person WHERE "ownerId" = ANY(%s::uuid[]) AND NOT "isHidden"
            AND "birthDate" IS NOT NULL AND name <> ''""", (sorted(owners),)).fetchall()

    def openable(self, user: UUID) -> list[tuple]:
        """(photo, owner, lat, lon, days since 1970, whether a camera is known) of every photo this person can open in Immich, as visible_to has it."""
        return self.conn.execute("""SELECT a.id, a."ownerId", e.latitude, e.longitude, a."localDateTime"::date - DATE '1970-01-01', e.make IS NOT NULL
            FROM public.asset a LEFT JOIN public.asset_exif e ON e."assetId" = a.id WHERE a.type='IMAGE' AND a."deletedAt" IS NULL AND (
              a.visibility IN ('timeline','archive') AND a."ownerId" = %(user)s
              OR a.visibility = 'timeline' AND a."ownerId" IN (SELECT "sharedById" FROM public.partner WHERE "sharedWithId" = %(user)s)
              OR a.visibility IN ('timeline','archive') AND (a.id = ANY(%(lent)s) OR a.id IN (SELECT x."assetId" FROM public.album_asset x
                   JOIN public.album_user u ON u."albumId" = x."albumId" JOIN public.album b ON b.id = x."albumId" WHERE u."userId" = %(user)s AND b."deletedAt" IS NULL)))
            ORDER BY a."localDateTime", a.id""", {"user": user, "lent": [p for r in self._lent() if user in r[2] for p in r[4]]}).fetchall()

    def whereabouts(self, ids: list) -> list[tuple]:
        """(photo, time, lat, lon, city, country) of those with a position."""
        return self.conn.execute("""SELECT a.id, a."localDateTime", e.latitude, e.longitude, e.city, e.country FROM public.asset a JOIN public.asset_exif e ON e."assetId" = a.id
            WHERE a.id = ANY(%s::uuid[]) AND a."deletedAt" IS NULL AND a.visibility IN ('timeline','archive') AND e.latitude IS NOT NULL AND e.longitude IS NOT NULL""", (ids,)).fetchall()

    def towns(self, spots: list[tuple[float, float]], within_km: float = 60) -> list[str | None]:
        """The nearest town to each of these, from the list Immich itself looks places up in. Immich names only what is close to one."""
        if not spots:
            return []
        try:
            found = dict(self.conn.execute("""SELECT s.n, t.name FROM unnest(%s::float8[], %s::float8[]) WITH ORDINALITY s(lat, lon, n), LATERAL (
              SELECT g.name, ll_to_earth_public(g.latitude, g.longitude) AS at FROM public.geodata_places g
              ORDER BY ll_to_earth_public(g.latitude, g.longitude) <-> ll_to_earth_public(s.lat, s.lon) LIMIT 1) t
            WHERE earth_distance(t.at, ll_to_earth_public(s.lat, s.lon)) <= %s""", ([a for a, _ in spots], [b for _, b in spots], within_km * 1000)).fetchall())
        except (psycopg.errors.InsufficientPrivilege, psycopg.errors.UndefinedTable):  # Immich makes this table anew with each new list of places, and our right to read it is gone
            return [None] * len(spots)
        return [found.get(n + 1) for n in range(len(spots))]

    def upload_links(self, albums: list[UUID]) -> dict[UUID, datetime]:
        """{album: since when a link lets guests add photos to it}, of links that are there now."""
        return dict(self.conn.execute('SELECT "albumId", min("createdAt") FROM public.shared_link WHERE "albumId" = ANY(%s) AND "allowUpload" GROUP BY 1', (albums,)).fetchall())

    def album_added(self, albums: list[UUID]) -> list[tuple]:
        """(album, photo, its owner, when Immich got it, when it was added) of all photos in these albums."""
        return self.conn.execute("""SELECT x."albumId", a.id, a."ownerId", a."createdAt", x."createdAt" FROM public.album_asset x JOIN public.asset a ON a.id = x."assetId"
            WHERE x."albumId" = ANY(%s) AND a.type='IMAGE' AND a."deletedAt" IS NULL AND a.visibility IN ('timeline','archive') ORDER BY x."createdAt", a.id""", (albums,)).fetchall()

    def opens(self, user: UUID, album: str) -> bool:
        """Whether this album is in Immich and shown to this person there."""
        return bool(self.conn.execute("""SELECT 1 FROM public.album a JOIN public.album_user u ON u."albumId" = a.id
            WHERE a.id=%s::uuid AND u."userId"=%s AND a."deletedAt" IS NULL""", (album, user)).fetchone())

    def albums_now(self, albums: list[UUID]) -> dict[UUID, dict]:
        """These albums as they are in Immich, if they are still there. editors: who may change them, their owner too."""
        out = {i: {"title": t, "description": d or "", "editors": set(e or ()), "photos": set()} for i, t, d, e in self.conn.execute(
            """SELECT a.id, a."albumName", a.description, (SELECT array_agg(u."userId") FROM public.album_user u WHERE u."albumId" = a.id AND u.role::text IN ('owner','editor'))
            FROM public.album a WHERE a.id = ANY(%s) AND a."deletedAt" IS NULL""", (albums,))}
        for album, a in self.conn.execute('SELECT "albumId", "assetId" FROM public.album_asset WHERE "albumId" = ANY(%s)', (list(out),)):
            out[album]["photos"].add(a)
        return out

    def said_there(self, ids: list[UUID], root: str) -> dict[UUID, tuple]:
        """{photo: (owner, stars, favourite, description, its tags that start so)} of those that are not deleted."""
        return {r[0]: r[1:] for r in self.conn.execute("""SELECT a.id, a."ownerId", NULLIF(e.rating, 0), a."isFavorite", btrim(COALESCE(e.description, '')),
                ARRAY(SELECT t.value FROM public.tag_asset x JOIN public.tag t ON t.id = x."tagId" WHERE x."assetId" = a.id AND starts_with(t.value, %s) AND t."userId" = a."ownerId")
            FROM public.asset a LEFT JOIN public.asset_exif e ON e."assetId" = a.id WHERE a.id = ANY(%s) AND a."deletedAt" IS NULL AND a.visibility IN ('timeline','archive')""", (root, ids))}

    def talk(self, albums: list[UUID]) -> list[tuple]:
        """(id, album, photo or None, who, comment or None for a like). Nothing if this login may not read it, see deploy/roles.sql."""
        if not self.conn.execute("SELECT to_regclass('public.activity') IS NOT NULL AND has_table_privilege('public.activity', 'SELECT')").fetchone()[0]:
            return []
        return self.conn.execute('SELECT id, "albumId", "assetId", "userId", CASE WHEN "isLiked" THEN NULL ELSE comment END FROM public.activity WHERE "albumId" = ANY(%s) ORDER BY "createdAt"', (albums,)).fetchall()

    def visible_to(self, user: UUID, ids: list[UUID], without=()) -> set[UUID]:
        """Which of these photos this person can already open in Immich: their own, a partner's, or in an album they are in. without: albums that
        do not count."""
        memo = getattr(self.conn, "memo", None)
        if memo is None or without:
            return self._open_to(user, ids, without)
        known = memo.setdefault(("open", user), {})
        if new := [i for i in dict.fromkeys(ids) if i not in known]:
            there = self._open_to(user, new)
            memo.setdefault(("open", user), known).update((i, i in there) for i in new)
        return {i for i in ids if known[i]}

    def _open_to(self, user: UUID, ids: list[UUID], without=()) -> set[UUID]:
        lent = {p for r in self._lent() if user in r[2] for p in r[4]}
        return {r[0] for r in self.conn.execute("""
            SELECT a.id FROM public.asset a WHERE a.id = ANY(%(ids)s) AND a."deletedAt" IS NULL AND (
              a.visibility IN ('timeline','archive') AND a."ownerId" = %(user)s
              OR a.visibility = 'timeline' AND EXISTS (SELECT 1 FROM public.partner p
                   WHERE p."sharedById" = a."ownerId" AND p."sharedWithId" = %(user)s)
              OR a.visibility IN ('timeline','archive') AND a.id = ANY(%(lent)s)
              OR a.visibility IN ('timeline','archive') AND EXISTS (SELECT 1 FROM public.album_asset x
                   JOIN public.album_user u ON u."albumId" = x."albumId" JOIN public.album b ON b.id = x."albumId"
                   WHERE x."assetId" = a.id AND u."userId" = %(user)s AND b."deletedAt" IS NULL AND b.id <> ALL(%(without)s)))""", {"without": list(without), "ids": ids, "user": user, "lent": [i for i in ids if i in lent]})}

    def album_owner(self, album_id: UUID) -> UUID | None:
        row = self.conn.execute(
            'SELECT u."userId" FROM public.album_user u JOIN public.album a ON a.id = u."albumId" '
            "WHERE a.id = %s AND a.\"deletedAt\" IS NULL AND u.role = 'owner'", (album_id,)).fetchone()
        return row[0] if row else None

    def current_state(self, asset_ids: list[UUID]) -> dict[UUID, dict]:
        """What a publisher must know so it never overwrites a user's own curation."""
        rows = self.conn.execute(
            'SELECT a.id, a."ownerId", e.rating, a.visibility::text, a."stackId", a."isFavorite" '
            'FROM public.asset a LEFT JOIN public.asset_exif e ON e."assetId" = a.id '
            'WHERE a.id = ANY(%s) AND a."deletedAt" IS NULL', (asset_ids,))
        return {r[0]: {"owner_id": r[1], "rating": r[2], "visibility": r[3], "stack_id": r[4], "favorite": r[5]}
                for r in rows}
