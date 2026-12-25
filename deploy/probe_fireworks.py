"""One-off Fireworks probe with synthetic images. Costs a few cents.

Run it yourself in a terminal; the key is read from FIREWORKS_API_KEY or a hidden prompt,
and is never written anywhere:

    .venv/bin/python deploy/probe_fireworks.py

Results (token counts, latency, status) go to local/fireworks-probe.json.
"""
import getpass
import json
import os
import random
import struct
import time
import zlib
from pathlib import Path

import httpx

from almanac.models import ModelSpec, Request
from almanac.models.fireworks import BASE_URL, Fireworks

M = "accounts/fireworks/models/"
MODELS = [M + "glm-5p3-flash", "accounts/fireworks/routers/glm-5p3-flash-flex",
          M + "deepseek-v4p1-flash-1214", M + "minimax-m4", M + "kimi-k3p1-pro"]
SIZES = [384, 768, 1440]
SCHEMA = {"type": "object", "properties": {"dominant_colour": {"type": "string"}},
          "required": ["dominant_colour"], "additionalProperties": False}


def png(size):
    """A red square with a little noise, so it does not compress to nothing."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    rng = random.Random(size)
    rows = b"".join(b"\x00" + bytes(v for _ in range(size) for v in (200, rng.randrange(32), 0))
                    for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def main():
    key = os.environ.get("FIREWORKS_API_KEY") or getpass.getpass("Fireworks API key (hidden): ")
    client, results = Fireworks(key, retries=2), []
    for model in MODELS:
        for size in SIZES:
            row = {"model": model, "size": size}
            start = time.monotonic()
            try:
                reply = client.complete(ModelSpec(model, 0, 0, 0), Request(
                    "probe", "What colour is this image?", SCHEMA, (png(size),), max_tokens=200))
                row.update(ok=True, input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
                           json_ok="dominant_colour" in json.loads(reply.text))
            except Exception as e:  # record every failure and carry on
                row.update(ok=False, error=f"{type(e).__name__}: {e}"[:200])
            row["seconds"] = round(time.monotonic() - start, 2)
            print(row)
            results.append(row)
    r = httpx.post(BASE_URL + "/decisions", headers={"Authorization": f"Bearer {key}"}, timeout=60, json={
        "model": M + "rune", "input": "14 photos over 2 hours. Tags: cake, candles.",
        "questions": [{"type": "predicate", "name": "celebration", "instructions": "Is this a celebration?"}]})
    results.append({"model": M + "rune", "status": r.status_code,
                    "body": r.json() if r.is_success else r.text[:200]})
    print(results[-1])
    out = Path(__file__).resolve().parents[1] / "local" / "fireworks-probe.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
