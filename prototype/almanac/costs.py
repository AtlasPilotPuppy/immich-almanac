"""What each step sends to whom, how much of a library that is, and what it costs. From this library's own numbers and prices; free."""
from __future__ import annotations

from almanac import watch
from almanac.compose import keys, special
from almanac.ledger import Ledger
from almanac.pipeline import ENOUGH
from almanac.quality import score


def _each(pipe, kind: str, model: str) -> float:
    """About what a caption of this kind costs with this model at today's price, the check by the judge included."""
    s = pipe.settings
    said, wrote = pipe.conn.execute("SELECT avg(input_tokens), avg(output_tokens) FROM almanac.model_call WHERE tier=%s AND model=%s AND status='ok' AND cost_usd > 0", (kind, s.models[model].id)).fetchone()
    return s.models[model].cost(int(said or 2000), int(wrote or 120)) + (s.models[s.judge].cost(2300, 0) if s.judge else 0)


def table(pipe) -> dict:
    """n: how many there are to do in the libraries looked at so far, done and not done. usd: for all of these."""
    c, s, who = pipe.conn, pipe.settings, watch.people(pipe)
    built = [u for u in who if c.execute("SELECT 1 FROM almanac.moment WHERE owner_id=%s LIMIT 1", (u,)).fetchone()]
    images = sum(pipe.db.count(u, s.date_floor) for u in built)
    one = lambda q, *a: c.execute(q, a).fetchone()[0] or 0
    kept = one("SELECT count(*) FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.left_out IS NULL AND a.behind IS NULL AND m.owner_id = ANY(%s)", built)
    trip = ("FROM almanac.trip_asset a JOIN almanac.trip t ON t.id = a.trip_id JOIN almanac.moment_asset x ON x.asset_id = a.asset_id JOIN almanac.moment m ON m.id = x.moment_id "
            "WHERE t.status <> 'refused' AND t.source <> 'album' AND m.owner_id = ANY(%s)")
    on_trips = one(f"SELECT count(DISTINCT a.asset_id) {trip}", built)
    scored = one("SELECT count(*) FROM almanac.photo_score WHERE draft IS NOT NULL AND owner_id = ANY(%s)", built)
    to_score = sum(len(score.waiting(pipe, u, owners={u})) for u in built)
    sets = one("SELECT count(DISTINCT m.id) FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id JOIN almanac.trip t ON t.id = x.trip_id WHERE t.status <> 'refused' AND t.source <> 'album' "
               "AND m.owner_id = ANY(%s) AND COALESCE((m.context->>'pictures')::int, (m.context->>'photos')::int) >= %s", built, ENOUGH)
    roots = c.execute("SELECT t.id, (SELECT count(*) FROM almanac.trip p WHERE p.parent = t.id) + 1 FROM almanac.trip t WHERE t.parent IS NULL AND t.source <> 'album' AND t.status <> 'refused' "
                      "AND t.members && %s::uuid[]", (built,)).fetchall()
    roots = [(*keys(special(c, t), s), parts) for t, parts in roots]
    great, small = ([(n, parts) for n, _, top, parts in roots if top == want] for want in (True, False))
    rows = [{"step": "Read, hold back, stack, sort into occasions and trips, place and weather", "by": "this server", "sends": "nothing", "n": images, "of": "images", "each": 0.0}]
    if score.judges(s):
        rows.append({"step": "Score", "by": ", then ".join(score.judges(s)) + (" where it is close" if len(score.judges(s)) > 1 else ""),
                     "sends": "one small copy, 512 pixels: the best frame of each view on a trip", "n": scored + to_score, "done": scored, "of": "photos", "each": score.usd(s)})
    if s.default_route:
        r = s.routes[s.default_route]
        rows.append({"step": "Label", "by": ", ".join(r.models), "sends": f"one contact sheet, up to 12 thumbnails, for an occasion with {ENOUGH} pictures or more", "n": sets, "of": "sheets", "each": s.usd_per_set(s.default_route)})
    w = s.writers
    if w.get("occasion"):
        plain = w["occasion"][0]
        rows.append({"step": "Caption the occasions", "by": plain, "sends": "the same sheet, with facts", "n": sets, "of": "captions", "each": _each(pipe, "occasion", plain)})
        for kind, name, sends in (("photo", "Caption key pictures", "one small copy, 512 pixels, with facts"), ("album", "Write album texts", "text only")):
            if not w.get(kind):
                continue
            count = lambda some: sum((n if kind == "photo" else parts) for n, parts in some)
            for some, model, which in ((great, w[kind][0], "special trips"), (small, plain, "other trips")):
                if some:
                    rows.append({"step": f"{name}, {which}", "by": model, "sends": sends, "n": count(some), "of": "pictures" if kind == "photo" else "texts", "each": _each(pipe, kind, model)})
    for r in rows:
        r["usd"] = r["n"] * r["each"]
        r["per_million_sent"], r["per_million_images"] = r["each"] * 1e6, r["usd"] / images * 1e6 if images else 0.0
    return {"libraries": len(built), "images": images, "kept": kept, "on_trips": on_trips, "rows": rows, "per_million_images": sum(r["per_million_images"] for r in rows), "usd": sum(r["usd"] for r in rows),
            "spent": Ledger(c).spent(), "budget": s.budget_usd,
            "ledger": [{"tier": t, "model": m.rsplit("/", 1)[-1], "calls": n, "usd": float(u)} for t, m, n, u in
                       c.execute("SELECT tier, model, count(*), sum(cost_usd) FROM almanac.model_call WHERE status <> 'failed' GROUP BY 1, 2 ORDER BY 4 DESC")]}
