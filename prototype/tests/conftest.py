"""Integration tests run against a schema-only copy of a real Immich database.

Set ALMANAC_TEST_DSN (see docs/development.md). The database is wiped by these tests,
so its name must end in _test.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from almanac import store


@pytest.fixture(scope="session")
def dsn():
    value = os.environ.get("ALMANAC_TEST_DSN")
    if not value:
        pytest.skip("ALMANAC_TEST_DSN not set")
    with psycopg.connect(value) as c:
        name = c.execute("select current_database()").fetchone()[0]
    assert name.endswith("_test"), "refusing to run against a non-test database"
    return value


@pytest.fixture
def conn(dsn):
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("DROP SCHEMA IF EXISTS almanac CASCADE")
        c.execute('TRUNCATE public."user", public.asset, public.stack, public.version_history, public.cluster_group CASCADE')
        c.execute("INSERT INTO public.version_history (version) VALUES ('4.0.0')")
        store.migrate(c)
        yield c


class Factory:
    def __init__(self, conn):
        self.conn, self.n = conn, 0
        self.start = datetime(2023, 5, 1, tzinfo=timezone.utc)

    def user(self):
        uid, group = uuid.uuid4(), uuid.uuid4()
        self.conn.execute("INSERT INTO public.cluster_group (id) VALUES (%s)", (group,))
        self.conn.execute('INSERT INTO public."user" (id, email, name, "clusterGroupId") VALUES (%s,%s,%s,%s)',
                          (uid, f"{uid}@example.test", "Test User", group))
        return uid

    def asset(self, owner, *, taken=None, rating=None, visibility="timeline"):
        self.n += 1
        aid, taken = uuid.uuid4(), taken or self.start + timedelta(seconds=self.n)
        self.conn.execute(
            'INSERT INTO public.asset (id, "ownerId", type, "originalPath", "fileCreatedAt", '
            '"fileModifiedAt", "localDateTime", "originalFileName", checksum, "checksumAlgorithm", '
            'visibility) VALUES (%s,%s,\'IMAGE\',%s,%s,%s,%s,%s,%s,\'sha1\',%s)',
            (aid, owner, f"/usr/src/app/upload/library/{aid}.jpg", taken, taken, taken,
             aid.hex.translate(str.maketrans("0123456789", "ghijklmnop")) + ".jpg", aid.bytes, visibility))  # without digits: they could look like a date
        self.conn.execute('INSERT INTO public.asset_exif ("assetId", rating) VALUES (%s,%s)', (aid, rating))
        return aid


@pytest.fixture
def make(conn):
    return Factory(conn)
