"""What the file and the pixels tell about a photo, in words for a person who judges it, and as a reason for a score. Free and local."""
from __future__ import annotations

from bisect import bisect_left

from almanac import quality
from almanac.context import seconds, sun

INCH = 2.54
HAND, WALL = 300, 150        # pixels per inch for a print held in the hand, and for one seen from about a metre (docs/research/photo-judging.md)
PHONE = 15                   # mm: shorter lenses than this are in phones, where the 1/focal length rule does not apply as it stands
STILL = 1 / 15               # seconds a stabilised phone is held still for


def _number(x) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".")


def _shutter(s: float) -> str:
    return f"1/{round(1 / s)} s" if s < 0.4 else f"{_number(s)} s"


def shaky(focal, shutter) -> bool:
    """Exposed for more than twice as long as the old rule for a hand-held camera allows: 1/focal length, for a small sensor 1/1.5 of it."""
    return bool(shutter) and (shutter > STILL if not focal or focal < PHONE else shutter > 2 / (1.5 * focal))


def prints(width, height) -> dict | None:
    """The largest good print in cm, by the pixels alone."""
    if not width or not height:
        return None
    size = lambda ppi: [round(x / ppi * INCH) for x in sorted((width, height), reverse=True)]
    return {"megapixels": round(width * height / 1e6, 1), "hand": size(HAND), "wall": size(WALL)}


def of_file(d: dict) -> list[str]:
    """d: a row of ImmichDB.details."""
    s = seconds(d.get("shutter"))
    out = [", ".join(x for x in (d.get("camera"), f"{_number(d['focal'])} mm" if d.get("focal") else None, f"f/{_number(d['f'])}" if d.get("f") else None,
                                 _shutter(s) if s else None, f"ISO {d['iso']}" if d.get("iso") else None) if x)]
    if size := prints(d.get("width"), d.get("height")):
        out.append(f"{_number(size['megapixels'])} megapixels: enough for {size['hand'][0]} x {size['hand'][1]} cm in the hand, {size['wall'][0]} x {size['wall'][1]} cm on a wall")
    if shaky(d.get("focal"), s):
        out.append("Exposed longer than a hand holds still" + (", so it needed a tripod or a rest" if s >= 0.5 else ""))
    if (d.get("iso") or 0) >= 3200:
        out.append("Very high ISO: grain is to be expected")
    if d.get("lat") is not None and d.get("lon") is not None and d.get("utc"):
        h = sun(d["utc"], d["lat"], d["lon"])
        out.append(f"Sun {abs(h):.0f}° {'above' if h >= 0 else 'below'} the horizon: " + (
            "night" if h < -12 else "last or first light" if h < -4 else "golden hour" if h < 8 else "low sun" if h < 25 else "high sun, short hard shadows if it was clear" if h > 50 else "daylight"))
    return [x for x in out if x]


def of_pixels(kind: str, m: dict, others: list[float] | None = None) -> dict[str, list[str]]:
    """{dimension: what was measured}. others: the sharpness of other photos of this kind, sorted."""
    out: dict[str, list[str]] = {}
    say = lambda dim, *text: out.setdefault(dim, []).extend(t for t in text if t)
    f = quality.focus(kind, m)
    if f is not None and others and len(others) >= 30:
        say("sharpness", f"Sharper than {round(100 * bisect_left(others, f) / len(others))}% of your photos of this kind")
    faces = m["faces"]
    big = [x for x in faces if x[0] >= faces[0][0] / 4] if faces else []
    if len(big) > 1 and max(x[1] for x in big) - min(x[1] for x in big) > 0.6:
        say("sharpness", "Some faces are much softer than others")
    say("exposure", f"{m['white']:.0%} of it is burnt out" if m["white"] > 0.03 else None, f"{m['black']:.0%} of it is black" if m["black"] > 0.1 else None,
        "Little contrast: hazy or flat" if m["contrast"] < 0.35 else "Tones from dark to bright" if m["contrast"] > 0.7 else None, "Grain is visible" if m["noise"] > 3 else None)
    if big:
        face = sum(x[2] for x in big) / len(big)
        say("light", "Faces are much darker than the rest" if face < m["light"] - 0.15 else None, "Faces are very dark" if face < 0.2 else None)
        say("subject", f"The largest face takes {faces[0][0]:.0%} of the picture" if faces[0][0] >= 0.01 else "Faces are very small")
    if m.get("cut"):
        say("composition", "A face touches the edge")
    if kind in ("landscape", "aerial") and m.get("lean") is not None and 1 <= abs(m["lean"]) <= 6:  # elsewhere long lines are ropes and roads
        say("composition", f"A long line leans by {abs(m['lean']):.0f}°. Is it the horizon?")
    if m["mirror"] > 0.85:
        say("composition", "Left and right are much alike")
    say("colour", "Hardly any colour" if m["vivid"] < 12 else "Strong colours" if m["vivid"] > 80 else None, "Grey parts look warm" if m["warm"] > 25 else "Grey parts look cold" if m["warm"] < -25 else None)
    return {k: v for k, v in out.items() if v}
