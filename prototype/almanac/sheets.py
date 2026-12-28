"""Small copies and contact sheets. Always from Immich's previews or thumbnails, never from originals, and without metadata."""
from __future__ import annotations

import io
import os
import time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageOps


def jpeg(path, side=768) -> bytes:
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    image.thumbnail((side, side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def cut_out(path, box, side=250) -> bytes:
    """A square around a face. box: left, top, right, bottom from 0 to 1."""
    image = Image.open(path).convert("RGB")
    x, y = (box[0] + box[2]) / 2 * image.width, (box[1] + box[3]) / 2 * image.height
    half = max(8, 0.75 * max((box[2] - box[0]) * image.width, (box[3] - box[1]) * image.height))
    image = image.crop(tuple(map(round, (max(0, x - half), max(0, y - half), min(image.width, x + half), min(image.height, y + half)))))
    out = io.BytesIO()
    ImageOps.fit(image, (side, side)).save(out, "JPEG", quality=85)
    return out.getvalue()


class Files:
    """Which pictures can be opened. One that could is asked for again only after a day, one that could not each time: a big library has a hundred thousand of
    them, and looking for each costs more than all the rest of a sort. Some of the known ones are looked for each time, so that a folder that went away is noticed."""
    AGAIN, SOME = 86400, 50

    def __init__(self):
        self._good: set[int] = set()  # the hash of each path: the paths of a whole server take a lot of room
        self._since = time.monotonic()

    def readable(self, paths) -> list[bool]:
        if time.monotonic() - self._since > self.AGAIN:
            self._good, self._since = set(), time.monotonic()
        paths = list(paths)
        good = [bool(p) and hash(p) in self._good for p in paths]
        known = [i for i, ok in enumerate(good) if ok]
        if known and not any(readable([paths[i] for i in known[::len(known) // self.SOME + 1]])):
            self._good, good = set(), [False] * len(paths)
        todo = [i for i, ok in enumerate(good) if not ok]
        for i, ok in zip(todo, readable([paths[i] for i in todo]) if todo else ()):
            good[i] = ok
            if ok:
                self._good.add(hash(paths[i]))
        return good


def readable(paths) -> list[bool]:
    """Whether there is a file with something in it at each path. Immich can know a picture of which the file is gone."""
    def there(path):
        try:
            return bool(path) and os.stat(path).st_size > 0
        except OSError:
            return False
    paths, some = list(paths), 500  # at a time: handing each path to a thread takes longer than looking
    with ThreadPoolExecutor(16) as pool:
        return [x for part in pool.map(lambda i: [there(p) for p in paths[i:i + some]], range(0, len(paths), some)) for x in part]


def sheet(paths, columns, tile, numbered=False) -> bytes:
    """One picture of all these. The place of one that is missing or broken stays black, so that the others keep their numbers; an error only if none can be read."""
    images = []
    for path in paths:
        try:
            image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        except OSError:
            images.append(None)
            continue
        image.thumbnail((tile - 6, tile - 6))
        images.append(image)
    if not any(images):
        raise OSError("none of the pictures can be read")
    rows = -(-len(images) // columns)
    canvas = Image.new("RGB", (columns * tile, rows * tile), "black")
    for i, image in enumerate(images):
        if image is None:
            continue
        x, y = i % columns * tile, i // columns * tile
        canvas.paste(image, (x + (tile - image.width) // 2, y + (tile - image.height) // 2))
        if numbered:
            draw = ImageDraw.Draw(canvas)
            draw.rectangle((x, y, x + 44, y + 40), fill="white")
            draw.text((x + 8, y + 2), str(i + 1), fill="black", font_size=32)
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=85)
    return out.getvalue()
