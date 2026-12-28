"""Medium pictures for the tiles of a page: Immich has one of 250 px and one of 1440, and forty of the large ones are 15 MB. Each is made once and kept on
this server."""
from __future__ import annotations

import hashlib
import io
import os
import threading
import time
from pathlib import Path

from PIL import Image, ImageOps

SIDE, KEPT = 720, 30 * 86400  # pixels, and seconds until a copy is made anew: then nothing stays of a photo that was deleted


class Small:
    def __init__(self, folder: Path):
        self.folder, self._tidied, self._lock, self._few = folder, 0.0, threading.Lock(), threading.Semaphore(2)

    def get(self, file: Path) -> bytes | None:
        """The medium picture of this file, or the file itself if it cannot be made smaller."""
        try:
            stat = file.stat()
        except OSError:
            return None
        kept = self.folder / hashlib.sha256(f"{file}|{stat.st_mtime_ns}|{stat.st_size}|{SIDE}".encode()).hexdigest()
        try:
            if time.time() - kept.stat().st_mtime < KEPT:
                return kept.read_bytes()
        except OSError:
            pass
        with self._few:  # a page asks for many at once, and the other pages should not wait for them
            data = self._make(file)
        if data is None:
            return file.read_bytes()
        try:
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            new = kept.with_suffix(f".{os.getpid()}-{threading.get_ident()}")
            new.write_bytes(data)
            new.replace(kept)
            self._tidy()
        except OSError:
            pass  # a full disk or a read-only folder: it works without copies
        return data

    @staticmethod
    def _make(file: Path) -> bytes | None:
        try:
            with Image.open(file) as im:
                im.draft("RGB", (SIDE, SIDE))  # reads a JPEG at half its size or less
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((SIDE, SIDE))
                out = io.BytesIO()
                im.save(out, "WEBP", quality=78, method=3)
                return out.getvalue()
        except (OSError, ValueError, Image.DecompressionBombError):
            return None

    def _tidy(self) -> None:
        with self._lock:
            if time.monotonic() - self._tidied < 3600 and self._tidied:
                return
            self._tidied = time.monotonic()
        for f in self.folder.iterdir():
            try:
                if time.time() - f.stat().st_mtime > KEPT:
                    f.unlink()
            except OSError:
                pass
