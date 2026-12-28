"""Writes into Immich's own database, for a server that allows it (db_write), where a person's key is missing or may not: scores as tags and
stars, and names of faces. It offers the few calls of ImmichAPI that this takes, so what decides about them stays in one place.

The login (almanac_rw, see deploy/roles-write.sql) can change nothing else, above all no photo. Immich checks nothing here, so this checks whose each
row is. Two things differ from Immich's own way: open pages show the change after a reload, and no XMP file is written beside the photo until
Immich does so for another reason. docs/research/immich-capabilities.md has the rules it follows."""
from __future__ import annotations

from uuid import UUID

import psycopg

ROOT = "Almanac/"  # only tags under this are ever touched


class Direct:
    def __init__(self, conn: psycopg.Connection, owner: UUID):
        """conn: autocommit, so that each call is one short transaction. Phones could miss the changes of a long one."""
        self.conn, self.owner = conn, owner

    def version(self) -> str:
        return self.conn.execute('SELECT version FROM public.version_history ORDER BY "createdAt" DESC LIMIT 1').fetchone()[0]

    def me(self) -> str:
        return str(self.owner)

    def asset(self, asset: str) -> dict | None:
        row = self.conn.execute('SELECT e.rating, e.description FROM public.asset a LEFT JOIN public.asset_exif e ON e."assetId" = a.id WHERE a.id=%s AND a."ownerId"=%s AND a."deletedAt" IS NULL', (asset, self.owner)).fetchone()
        return row and {"ownerId": str(self.owner), "exifInfo": {"rating": row[0], "description": row[1]}}

    def name_person(self, person: str, name: str) -> None:
        self.conn.execute('UPDATE public.person SET name=%s WHERE "personGroupId"=%s AND "ownerId"=%s', (name, person, self.owner))

    def rate(self, ids: list[str], stars: int | None) -> None:
        """Locked, as Immich does it, so that reading the file again does not undo it. None gives the lock back."""
        self.conn.execute("""UPDATE public.asset_exif e SET rating=%(n)s, "lockedProperties" = NULLIF(CASE WHEN %(n)s::int IS NULL THEN array_remove(e."lockedProperties", 'rating')
              ELSE ARRAY(SELECT DISTINCT unnest(e."lockedProperties" || ARRAY['rating']::varchar[])) END, '{}')
            FROM public.asset a WHERE a.id = e."assetId" AND a."ownerId"=%(u)s AND a.id = ANY(%(ids)s::uuid[])""", {"n": stars, "u": self.owner, "ids": ids})

    def describe(self, asset: str, text: str) -> None:
        try:
            self._describe(asset, text)
        except psycopg.errors.InsufficientPrivilege:
            raise RuntimeError("the login for writing into Immich may not write descriptions yet: run deploy/roles-write.sql again") from None

    def _describe(self, asset: str, text: str) -> None:
        self.conn.execute("""UPDATE public.asset_exif e SET description=%(t)s, "lockedProperties" = NULLIF(CASE WHEN %(t)s = '' THEN array_remove(e."lockedProperties", 'description')
              ELSE ARRAY(SELECT DISTINCT unnest(e."lockedProperties" || ARRAY['description']::varchar[])) END, '{}')
            FROM public.asset a WHERE a.id = e."assetId" AND a."ownerId"=%(u)s AND a.id=%(a)s""", {"t": text, "u": self.owner, "a": asset})

    def tags(self, names: list[str]) -> dict[str, str]:
        out = {}
        for name in names:
            if not name.startswith(ROOT):
                raise ValueError("not a tag of ours")
            parts, above = name.split("/"), None
            for i in range(len(parts)):
                above = self._tag("/".join(parts[:i + 1]), above)
            out[name] = str(above)
        return out

    def _tag(self, value: str, above: UUID | None) -> UUID:
        find = lambda: self.conn.execute('SELECT id FROM public.tag WHERE "userId"=%s AND value=%s', (self.owner, value)).fetchone()
        if row := find():
            return row[0]
        with self.conn.transaction():
            row = self.conn.execute('INSERT INTO public.tag ("userId", value, "parentId") VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id', (self.owner, value, above)).fetchone()
            if not row:  # Immich made it in the same moment
                return find()[0]
            self.conn.execute("INSERT INTO public.tag_closure (id_ancestor, id_descendant) SELECT id_ancestor, %(t)s FROM public.tag_closure WHERE id_descendant=%(a)s UNION SELECT %(t)s, %(t)s", {"t": row[0], "a": above})
            return row[0]

    def tag(self, tags: list[str], ids: list[str], on: bool = True) -> None:
        with self.conn.transaction():
            if on:
                self.conn.execute('INSERT INTO public.tag_asset ("assetId", "tagId") SELECT a.id, t.id FROM public.asset a JOIN public.tag t ON t."userId" = a."ownerId" '
                                  "WHERE t.id = ANY(%s::uuid[]) AND a.\"ownerId\"=%s AND a.id = ANY(%s::uuid[]) AND starts_with(t.value, %s) ON CONFLICT DO NOTHING", (tags, self.owner, ids, ROOT))
            else:
                self.conn.execute('DELETE FROM public.tag_asset x USING public.tag t WHERE t.id = x."tagId" AND t.id = ANY(%s::uuid[]) AND t."userId"=%s AND x."assetId" = ANY(%s::uuid[]) AND starts_with(t.value, %s)', (tags, self.owner, ids, ROOT))
            # Immich also keeps the names of all tags with the photo, for its search.
            self.conn.execute("""UPDATE public.asset_exif e SET tags = NULLIF(ARRAY(SELECT t.value FROM public.tag_asset x JOIN public.tag t ON t.id = x."tagId" WHERE x."assetId" = e."assetId" ORDER BY 1), '{}'),
                  "lockedProperties" = ARRAY(SELECT DISTINCT unnest(e."lockedProperties" || ARRAY['tags']::varchar[]))
                FROM public.asset a WHERE a.id = e."assetId" AND a."ownerId"=%s AND a.id = ANY(%s::uuid[])""", (self.owner, ids))
