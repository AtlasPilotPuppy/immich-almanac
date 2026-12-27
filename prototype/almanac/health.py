"""How good the library is for this, before anything is spent: what is missing, and what would help most."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone

import numpy as np

from almanac.moments.segment import moments
from almanac.moments.trips import Photos


def share(part, whole):
    return round(part / whole, 3) if whole else None


def by_period(p: Photos, period="year") -> list[dict]:
    """One row per year, or per quarter."""
    r, rows = p.rows, []
    stamp = [datetime.fromtimestamp(t, timezone.utc) for t in p.when]
    keys = [str(s.year) if period == "year" else f"{s.year} Q{(s.month + 2) // 3}" for s in stamp]
    for key in sorted(set(keys)):
        ix = [i for i, k in enumerate(keys) if k == key]
        why = Counter(p.left_out.get(r["id"][i]) for i in ix)
        own, filled = ~np.isnan(p.own_place[ix, 0]), ~np.isnan(p.place[ix, 0])
        rows.append({"period": key, "photos": len(ix), "place": share(int(own.sum()), len(ix)),
                     "place_after_filling": share(int(filled.sum()), len(ix)),
                     "camera": share(sum(bool(r["make"][i]) for i in ix), len(ix)),
                     "received": sum(n for k, n in why.items() if k and k not in ("screenshot", "document", "maybe private", "kept private", "no file")),
                     "screenshots": sum(p.left_out.get(r["id"][i]) in ("screenshot", "document")
                                            or str(r["file"][i]).lower().startswith("screen") for i in ix)})
    return rows


def cameras_without_place(p: Photos) -> list[dict]:
    total, missing = Counter(), Counter()
    for i, camera in enumerate(p.rows["camera"]):
        if camera:
            total[camera] += 1
            missing[camera] += bool(np.isnan(p.place[i, 0]))
    return [{"camera": c, "photos": total[c], "without_place": n} for c, n in missing.most_common(6) if n >= 100 and n >= total[c] / 2]


def people(faces, known) -> dict:
    """faces: (photo, name or None) per face. known: everyone recognised, most photos first."""
    with_face, with_name = {a for a, _ in faces}, {a for a, n in faces if n}
    unnamed = [(person, n, picture) for person, name, n, picture in known if not name]
    return {"named": sum(bool(name) for _, name, _, _ in known), "photos_with_faces": len(with_face),
            "photos_with_a_name": share(len(with_name), len(with_face)),
            "faces_named": share(sum(bool(n) for _, n in faces), len(faces)),
            "name_next": [{"person": x, "photos": n, "picture": pic} for x, n, pic in unnamed[:12] if n >= 20]}


def check(p: Photos, faces, known) -> dict:
    """Everything the page shows for one person's library."""
    n = len(p)
    if p.vecs is not None and not p.left_out:
        names = list(zip(p.rows["file"], p.rows["make"]))
        for _, odd in moments(p.when, p.vecs, names):
            p.left_out.update({p.rows["id"][i]: why for i, why in odd.items()})
    years = by_period(p)
    out = {"photos": n, "years": years, "quarters": by_period(p, "quarter"), "cameras": cameras_without_place(p),
           "people": people(faces, known), "no_preview": sum(not x for x in p.rows["preview"]),
           "no_vector": None if p.vecs is None else int((~p.vecs.any(1)).sum()),
           "liked": sum(x > 0 for x in p.rows["liked"])}
    out["advice"] = advice(out)
    return out


def advice(h: dict) -> list[dict]:
    """[{"what", "do", "gain"}], the most useful first. gain: photos that would become better described."""
    out, n = [], h["photos"]
    if not n:
        return [{"what": "No photos since the start date.", "do": "Check the date floor in the settings.", "gain": 0}]
    for y in h["years"]:
        lost = round((1 - y["place_after_filling"]) * y["photos"])
        if y["place_after_filling"] < 0.6 and lost >= 200:
            out.append({"what": f"{y['period']}: {lost:,} photos have no place, even after borrowing it from photos taken "
                                "within half an hour. Trips in that year may be missed or cut short.",
                        "do": "In Immich, select photos of one day and use 'Change location'. Start with days you were away.",
                        "gain": lost})
        plain = round((1 - y["camera"]) * y["photos"])
        if y["camera"] < 0.7 and plain >= 200:
            out.append({"what": f"{y['period']}: {plain:,} photos carry no camera details. These are often scans, exports or pictures "
                                "from other people, and their dates may be the day they were saved.",
                        "do": "Look through that year in Immich and correct the dates of anything that is older.", "gain": plain // 2})
    for c in h["cameras"]:
        out.append({"what": f"{c['camera']} saves no place: {c['without_place']:,} of its {c['photos']:,} photos have none.",
                    "do": "Turn on location for that camera or its phone app. For old photos, a phone photo taken at the same "
                          "time fills the gap, so check that both clocks agree.", "gain": c["without_place"] // 2})
    who = h["people"]
    if who["name_next"] and (who["photos_with_a_name"] or 0) < 0.7:
        gain = sum(x["photos"] for x in who["name_next"][:5])
        out.append({"what": f"Only {who['photos_with_a_name'] or 0:.0%} of the photos with faces show someone you have named.",
                    "do": f"Name the first few people below in Immich. The top five are in about {gain:,} photos. "
                          "Trip titles can then say who, not only where.", "gain": gain})
    if h["no_preview"]:
        out.append({"what": f"{h['no_preview']:,} photos have no preview, usually because the original is missing or damaged.",
                    "do": "An admin can run the 'Generate thumbnails' job for missing ones.", "gain": h["no_preview"]})
    if h["no_vector"]:
        out.append({"what": f"{h['no_vector']:,} photos are not in Immich's smart search yet, so scenes cannot be compared.",
                    "do": "An admin can run the 'Smart search' job for missing ones.", "gain": h["no_vector"]})
    return sorted(out, key=lambda a: -a["gain"])


def text(name: str, h: dict) -> str:
    pct = lambda x: "-" if x is None else f"{x:.0%}"
    lines = [f"{name}: {h['photos']:,} photos", "  period  photos   place  after filling  camera  received  screenshots"]
    lines += [f"  {y['period']:<7}{y['photos']:>7,}{pct(y['place']):>8}{pct(y['place_after_filling']):>15}{pct(y['camera']):>8}"
              f"{y['received']:>10,}{y['screenshots']:>13,}" for y in h["years"]]
    w = h["people"]
    lines += [f"  people: {w['named']} named; {pct(w['photos_with_a_name'])} of {w['photos_with_faces']:,} photos with faces show a named person"]
    lines += [f"  - {a['what']}\n    {a['do']}" for a in h["advice"]]
    return "\n".join(lines)
