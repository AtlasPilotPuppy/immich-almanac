"""The background of the maps, from an online service (map_url in the settings, in the OpenMapTiles layout). Only this server asks it, for what
somebody looks at, and keeps a copy for a while. The service so learns which areas are looked at, but neither by whom nor what lies there: no
photo, name or address goes along. Without map_url nothing is asked, and the maps show their points on a plain ground."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

import httpx

MOST, ROOM = 4_000_000, 500_000_000  # bytes of one answer, and of all that is kept
DAY = 86400
KINDS = (  # what a page may ask for, how long it is kept, what it is
    (re.compile(r"styles/(positron|dark|bright|liberty|fiord)"), DAY, "application/json"),
    (re.compile(r"planet"), DAY, "application/json"),
    (re.compile(r"planet/[A-Za-z0-9_-]{1,40}/\d{1,2}/\d{1,7}/\d{1,7}\.pbf"), 30 * DAY, "application/x-protobuf"),
    (re.compile(r"natural_earth/[a-z0-9]{1,20}/\d{1,2}/\d{1,7}/\d{1,7}\.png"), 30 * DAY, "image/png"),
    (re.compile(r"fonts/[A-Za-z0-9 ,_-]{1,120}/\d{1,5}-\d{1,5}\.pbf"), 30 * DAY, "application/x-protobuf"),
    (re.compile(r"sprites/[A-Za-z0-9_-]{1,40}/[A-Za-z0-9_-]{1,40}(@2x)?\.json"), DAY, "application/json"),
    (re.compile(r"sprites/[A-Za-z0-9_-]{1,40}/[A-Za-z0-9_-]{1,40}(@2x)?\.png"), DAY, "image/png"),
)
HERE = "/api/map/"


class Tiles:
    def __init__(self, url: str, folder: Path, client: httpx.Client | None = None):
        self.url, self.folder = url.rstrip("/"), folder
        self.client = client or httpx.Client(timeout=15, headers={"User-Agent": "photo-map/1.0"}, limits=httpx.Limits(max_connections=8))
        self._tidied, self._lock = time.monotonic(), threading.Lock()

    def get(self, path: str) -> tuple[str, bytes] | None:
        """(kind, data), or None: not a part of a map, or the service has nothing there."""
        known = next(((keep, kind) for form, keep, kind in KINDS if form.fullmatch(path)), None)
        if not known or not self.url:
            return None
        keep, kind = known
        file = self.folder / hashlib.sha256(f"{self.url}/{path}".encode()).hexdigest()
        try:
            old = time.time() - file.stat().st_mtime
        except OSError:
            old = None
        if old is None or old > keep:
            data = self._fetch(path, kind)
            if data is not None:
                self._keep(file, data)
                return kind, data
            if old is None:
                return None
        return kind, file.read_bytes()  # an old copy is better than a hole in the map

    def _fetch(self, path: str, kind: str) -> bytes | None:
        try:
            with self.client.stream("GET", f"{self.url}/{path}") as r:  # never onward to another address
                if r.status_code == 204:
                    return b""  # nothing but sea
                if r.status_code != 200:
                    return None
                data = b""
                for part in r.iter_bytes():
                    data += part
                    if len(data) > MOST:
                        return None
        except httpx.HTTPError:
            return None
        if kind != "application/json":
            return data
        try:
            json.loads(data)
        except ValueError:
            return None
        return data.replace(self.url.encode() + b"/", HERE.encode())  # the page adds its own address

    def _keep(self, file: Path, data: bytes) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            new = file.with_suffix(f".{os.getpid()}-{threading.get_ident()}")
            new.write_bytes(data)
            new.replace(file)
            with self._lock:
                if time.monotonic() - self._tidied < 3600:
                    return
                self._tidied = time.monotonic()
            self.tidy()
        except OSError:
            pass  # a full disk or a read-only folder: the map works without copies

    def tidy(self) -> None:
        all_, room = sorted(((f.stat().st_mtime, f.stat().st_size, f) for f in self.folder.iterdir()), reverse=True), ROOM
        for _, size, f in all_:
            room -= size
            if room < 0:
                f.unlink(missing_ok=True)
