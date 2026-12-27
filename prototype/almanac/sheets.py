"""Small copies and contact sheets. Always from Immich's previews or thumbnails, never from originals, and without metadata."""
from __future__ import annotations

import io
import os
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageOps


def jpeg(path, side=768) -> bytes:
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    image.thumbnail((side, side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def readable(paths) -> list[bool]:
    """Whether there is a file with something in it at each path. Immich can know a picture of which the file is gone."""
    def there(path):
        try:
            return bool(path) and os.stat(path).st_size > 0
        except OSError:
            return False
    with ThreadPoolExecutor(16) as pool:
        return list(pool.map(there, paths))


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
