"""The facts about an occasion that a writer may use, worked out here. Weather: almanac.weather."""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from collections import Counter
from datetime import datetime, timedelta, timezone

import numpy as np

from almanac.moments.timeline import km

SAME_HILL_KM = 10           # a height is borrowed from another photo of the trip within this distance


def sun(at: datetime, lat: float, lon: float) -> float:
    """Height of the sun in degrees. Good to a fraction of a degree (low-precision solar formula)."""
    n = (at - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).total_seconds() / 86400
    g, mean = math.radians((357.528 + 0.9856003 * n) % 360), (280.46 + 0.9856474 * n) % 360
    along = math.radians(mean + 1.915 * math.sin(g) + 0.02 * math.sin(2 * g))
    tilt = math.radians(23.439)
    right = math.atan2(math.cos(tilt) * math.sin(along), math.cos(along))
    decl = math.asin(math.sin(tilt) * math.sin(along))
    hour = math.radians(((18.697374558 + 24.06570982441908 * n) % 24) * 15 + lon) - right
    here = math.radians(lat)
    return math.degrees(math.asin(math.sin(here) * math.sin(decl) + math.cos(here) * math.cos(decl) * math.cos(hour)))


def daylight(first: datetime, last: datetime, lat: float, lon: float) -> str:
    a, b = sun(first, lat, lon), sun(last, lat, lon)
    rising = sun(first + timedelta(minutes=5), lat, lon) > a
    where = f"sun {a:.0f} degrees high" if abs(a - b) < 2 else f"sun from {a:.0f} to {b:.0f} degrees"
    if max(a, b) < -6:
        return "night"
    if min(a, b) < 1 and max(a, b) > -6:
        return f"{'around sunrise' if rising else 'around sunset'}, {where}"
    if min(a, b) < 8:
        return f"{'early morning, low sun' if rising else 'late light, low sun'}, {where}"
    return f"daylight, {where}"


def light(exposures) -> str | None:
    """How bright it was, from (iso, aperture, shutter) of each photo. 15 is full sun, 7 a lit room, 3 a dim street."""
    ev = sorted(math.log2(f * f / t) - math.log2(iso / 100) for iso, f, t in exposures if iso and f and t and t > 0)
    if not ev:
        return None
    name = lambda x: ("very dark" if x < 3 else "dim, as indoors or at night" if x < 8 else "shade, overcast or bright indoors" if x < 12
                      else "bright daylight" if x < 14.5 else "full sun")
    low, high = name(ev[len(ev) // 10]), name(ev[-1 - len(ev) // 10])
    return f"measured light: {low}" if low == high else f"measured light: from {low} to {high}"


def seconds(shutter) -> float | None:
    """'1/250' or '0.004' as Immich stores it."""
    try:
        top, _, bottom = str(shutter).partition("/")
        return float(top) / float(bottom or 1)
    except (ValueError, ZeroDivisionError):
        return None


def movement(when, place) -> str | None:
    """From photos with a place of their own, in time order."""
    ok = ~np.isnan(place[:, 0])
    when, place = when[ok], place[ok]
    if len(when) < 3:
        return None
    far = float(km(place[:, None], place[None]).max())
    if far < 1:
        return "stayed within a kilometre"
    took = float(when[-1] - when[0])
    speed = float(km(place[:-1], place[1:]).sum()) / max(took / 3600, 1e-9)
    if took < 300 or speed > 1000:  # a phone that lost its place, not a journey
        return None
    return f"moved over {far:.0f} km" + (f", on average about {round(speed, -1):.0f} km/h" if speed >= 40 else "")


def heights(paths: list[str]) -> dict[str, float]:
    """{file: metres above the sea} from the files themselves; Immich does not keep it. Empty without exiftool."""
    if not paths or not shutil.which("exiftool"):
        return {}
    parts = [paths[k::4] for k in range(4)]
    runs = [subprocess.Popen(["exiftool", "-j", "-n", "-fast2", "-GPSAltitude", *part], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for part in parts if part and all(p.startswith("/") for p in part)]
    out = {}
    for r in runs:
        text, _ = r.communicate(timeout=120)
        out |= {x["SourceFile"]: float(x["GPSAltitude"]) for x in json.loads(text or "[]") if isinstance(x.get("GPSAltitude"), (int, float)) and x["GPSAltitude"] > -100}
    return out


def height_near(spot, known) -> float | None:
    """known: [((lat, lon), metres)] of the trip's photos."""
    if not known:
        return None
    d = km(np.array(spot, float), np.array([k[0] for k in known], float))
    close = [known[i][1] for i in np.argsort(d)[:5] if d[i] <= SAME_HILL_KM]
    return float(np.median(close[:3])) if close else None


# --- people and text in the pictures ------------------------------------------------------------------------

def first(name: str) -> str:
    return (name.split() or [""])[0].casefold()


def cast(names) -> dict[str, str]:
    """{first name: P1}, the most often seen first. names: one entry for each time somebody was seen."""
    return {n: f"P{k + 1}" for k, (n, _) in enumerate(sorted(Counter(map(first, names)).items(), key=lambda x: (-x[1], x[0])))}


def name_words(names) -> set[str]:
    """Every part of these names, surnames too."""
    return {w for n in names if n for w in re.findall(r"[^\W\d_]{2,}", n.casefold())}


def coded(text: str, who: dict[str, str], known=()) -> str:
    """P1 for a name that somebody typed, or that a model read on a sign. Any other part of a known name becomes a dash.
    known: name_words of everybody the family knows."""
    out = re.sub(r"[^\W\d_]+", lambda m: who.get(m[0].casefold()) or ("–" if m[0].casefold() in known else m[0]), text)
    return re.sub(r"\b(P\d+)( –)+", r"\1", out)


def positions(faces, who: dict[str, str]) -> str:
    """'P1 left, P2 right, 2 others' for one picture. faces: (name or None, middle from 0 to 1), one for each face."""
    known, others = {}, 0
    for name, x in sorted(faces, key=lambda f: f[1]):
        if name and first(name) in who:
            known.setdefault(who[first(name)], x)
        else:
            others += 1
    side = lambda x: "left" if x < 0.4 else "right" if x > 0.6 else "middle"
    said = [f"{p} {side(x)}" if len(known) + others > 1 else p for p, x in known.items()]
    return ", ".join(said + ([f"{others} other{'s' if others > 1 else ''}"] if others else []))


SECRET = re.compile(r"(?i)pass ?(word|code|port|phrase)|wi[- ]?fi|(?<![^\W\d_])(account|acct|pin|otp|cvv|iban|ifsc|ssn|aadhaar|aadhar|pan card|credit card|debit card|api key|"
                    r"secret key|licen[cs]e no|identity card|visa no)(?![^\W\d_])|(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}(?!\d)|(\d[ -]?){13,}|\b[A-Z]{5}\d{4}[A-Z]\b")
PRIVATE_TEXT = re.compile(r"(?i)@|www|http|\.(com|org|net|in|de)\b|\b(street|st|road|rd|avenue|ave|lane|ln|drive|dr|marg|nagar|colony|sector|block|flat|house no|plot|apt|"
                          r"apartment|floor|phone|tel|mob|mobile|passport|licen[cs]e|account|password|wifi|wi-fi)\b.*\d|\d.*\b(street|st|road|rd|avenue|ave|lane|ln|drive|dr|marg|"
                          r"nagar|colony|sector|block|floor)\b|\b(password|passport|wifi|wi-fi)\b")


def unsecret(texts) -> list:
    """The words in one picture, or none at all when any of them hints at a password, a card or a paper: the secret is often on the next line."""
    return [] if any(SECRET.search(" ".join(str(x).split())) for x, _ in texts) else list(texts)


def signs(texts, names=(), every: bool = False) -> list[str]:
    """Readable words in the pictures, such as a sign or a summit board. Without anything that looks like a number, an address or a
    name of somebody known. texts: (text, how sure from 0 to 1); names: full names.
    every: the family approved names, numbers and addresses too. Passwords and papers stay out in any case."""
    hidden, out = set() if every else name_words(names), []
    for text, sure in texts:
        words = " ".join(str(text).split())
        if sure < 0.9 or len(re.sub(r"[\W\d_]", "", words)) < 4 or SECRET.search(words) or not every and (len(re.sub(r"\D", "", words)) >= 4 or PRIVATE_TEXT.search(words)):
            continue
        if any(w.casefold() in hidden for w in re.findall(r"\w+", words)):
            continue
        out.append(words[:50])
    return [w for w, _ in Counter(out).most_common(8)]
