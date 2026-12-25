"""Read-only Immich database access. All SQL that touches Immich tables for reading lives here."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

import psycopg
from psycopg.rows import class_row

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


class ImmichDB:
    def __init__(self, dsn: str):
        self.conn = psycopg.connect(dsn, autocommit=True)
        # Belt and braces: deploy/roles.sql also gives this role no write grants.
        self.conn.execute("SET default_transaction_read_only = on")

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
