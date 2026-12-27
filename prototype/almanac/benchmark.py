"""What one run did, cost and how good it was, as numbers that the next run can be held against. From the database alone; free.
Only counts, rates and prices: no name, place, photo or text gets in here."""
from __future__ import annotations

from almanac import judge

WRITES = ("occasion", "photo", "album")
STEP = {"score": "score", "detect": "label", "weight": "write", "judge": "write", **dict.fromkeys(WRITES, "write")}


def _part(n, of):
    return round(float(n) / float(of), 4) if of else None


def of(conn, run: int) -> dict:
    rows = lambda q, *a: conn.execute(q, a).fetchall()
    found = rows("SELECT state, steps, since, until, cardinality(people), look, went_at, ended_at FROM almanac.work WHERE id=%s", run)
    if not found or not found[0][6]:
        raise ValueError(f"run {run} has not sent anything")
    state, steps, since, until, people, look, begin, end = found[0]
    calls = [dict(zip(("tier", "model", "ok", "failed", "usd", "read", "kept", "wrote"), r)) for r in rows(
        "SELECT tier, model, count(*) FILTER (WHERE status='ok'), count(*) FILTER (WHERE status <> 'ok'), sum(cost_usd)::float, COALESCE(sum(input_tokens), 0), sum(cached_tokens), COALESCE(sum(output_tokens), 0) "
        "FROM almanac.model_call WHERE work_id=%s GROUP BY 1, 2 ORDER BY 1, 2", run)]
    busy = dict(rows("SELECT tier, count(DISTINCT date_trunc('minute', created_at)) FROM almanac.model_call WHERE work_id=%s GROUP BY 1", run))
    worked = rows("SELECT count(DISTINCT date_trunc('minute', created_at)) FROM almanac.model_call WHERE work_id=%s", run)[0][0]
    scored = rows("SELECT count(*), count(*) FILTER (WHERE drafted_by LIKE '%%+%%+%%') FROM almanac.photo_score WHERE work_id=%s AND draft IS NOT NULL", run)[0]
    sheets = rows("SELECT count(*), count(*) FILTER (WHERE things = 0), avg(scenes)::float, count(*) FILTER (WHERE n > 1) FROM (SELECT count(*) n, max(jsonb_array_length(a.answer->'activity')) things, "
                  "max(jsonb_array_length(a.answer->'scene')) scenes FROM almanac.answer a WHERE a.work_id=%s AND a.source <> 'person' "
                  "GROUP BY a.moment_id) x", run)[0]
    texts = rows("SELECT c.kind, CASE WHEN c.card->>'matched' LIKE '%%\"place: %%' THEN 'known' WHEN c.card->>'hints' LIKE '%%where this was is not known%%' THEN 'nearest' ELSE 'none' END, t.problems, t.judged, t.answer "
                 "FROM almanac.caption_text t JOIN almanac.caption c ON c.id = t.caption_id WHERE t.work_id=%s", run)

    def about(some):
        said = [(j, a) for _, _, _, j, a in some if j]
        marks = sorted(j.get("quality", 0) for j, _ in said)
        return {"n": len(some), "flagged": _part(sum(bool(p) for _, _, p, _, _ in some), len(some)), "a name that is not in the facts": _part(sum(any(x.startswith("the name") for x in p) for _, _, p, _, _ in some), len(some)),
                "unsupported": _part(sum(any(x.startswith("not in the facts") for x in judge.faults(a, j)) for j, a in said), len(said)),
                "wrong person": _part(sum(j.get("wrong_person", 0) >= judge.SURE for j, _ in said), len(said)), "event missed": _part(sum(j.get("missed", 0) >= judge.SURE for j, _ in said), len(said)),
                "quality": round(sum(marks) / len(marks), 2) if marks else None, "quality of the weakest tenth": round(marks[len(marks) // 10], 2) if marks else None}

    done = {"score": scored[0], "label": sheets[0], "write": len(texts)}
    usd = {s: sum(c["usd"] for c in calls if STEP.get(c["tier"]) == s) for s in done}
    albums = rows("SELECT count(*), percentile_cont(0.5) WITHIN GROUP (ORDER BY n), max(n), count(*) FILTER (WHERE n < 8), max(n / days) FROM (SELECT count(*) FILTER (WHERE a.chosen IS NOT NULL) n, max(t.last_day - t.first_day + 1)::float days "
                  "FROM almanac.trip t LEFT JOIN almanac.trip_asset a ON a.trip_id = t.id WHERE t.parent IS NULL AND t.source <> 'album' AND t.status <> 'refused' GROUP BY t.id) x")[0]
    both = rows("SELECT count(*), count(*) FILTER (WHERE same) FROM (SELECT bool_or(p.answer->'activity' ?| ARRAY(SELECT jsonb_array_elements_text(a.answer->'activity'))) same FROM almanac.answer p "
                "JOIN almanac.answer a ON a.moment_id = p.moment_id AND a.work_id=%s WHERE p.source='person' GROUP BY p.moment_id) x", run)[0]
    pick = lambda *tiers: [c for c in calls if c["tier"] in tiers]
    refused = sum(c["failed"] for c in pick("detect"))
    return {
        "run": {"id": run, "state": state, "steps": steps, "since": str(since), "until": str(until or end or "")[:10], "people": people, "somebody looked first": look,
                "minutes from start to end": round((end - begin).total_seconds() / 60) if end else None, "minutes at work": busy, "minutes at work in all": worked},
        "cost": {"usd": round(sum(usd.values()), 4), **{s: {"n": n, "usd": round(usd[s], 4), "usd per 1,000": round(usd[s] / n * 1000, 3) if n else None} for s, n in done.items()}},
        "calls": [{**c, "model": c["model"].rsplit("/", 1)[-1], "usd": round(c["usd"], 4), "from the provider's cache": _part(c["kept"], c["read"])} for c in calls],
        "score": {"asked a second model": _part(scored[1], scored[0])},
        "label": {"refused by the first model": _part(refused, sheets[0]), "asked a second model": _part(sheets[3], sheets[0]), "without an activity": _part(sheets[1], sheets[0]), "scenes per sheet": round(sheets[2], 2) if sheets[2] is not None else None,
                  "also labelled by a person": both[0], "with an activity in common": _part(both[1], both[0])},
        "write": {"all": about(texts), "tries per text": _part(sum(c["ok"] for c in pick(*WRITES)), len(texts)),
                  "by kind": {k: about([t for t in texts if t[0] == k]) for k in WRITES}, "by place": {k: about([t for t in texts if t[1] == k and t[0] != "album"]) for k in ("known", "nearest", "none")}},
        "albums as they are now": {"n": albums[0], "photos in the middle one": albums[1], "photos in the longest": albums[2], "with fewer than 8 photos": _part(albums[3], albums[0]), "most photos for a day": albums[4] and round(albums[4], 1)},
        "why refused": dict(rows("SELECT COALESCE(split_part(problem, ', ', 1), 'not kept'), count(*) FROM almanac.model_call WHERE work_id=%s AND status='failed' GROUP BY 1", run)),
        "failed for good": dict(rows("SELECT kind, count(*) FROM almanac.job WHERE work_id=%s AND state='dead' GROUP BY 1", run)),
    }


def flat(b: dict, at: str = "") -> dict[str, float]:
    out = {}
    for k, v in b.items():
        name = f"{at} / {k}" if at else k
        if isinstance(v, dict):
            out |= flat(v, name)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[name] = v
    return out


def against(new: dict, old: dict) -> list[tuple[str, float | None, float | None]]:
    """Every number of both, with the earlier one second. The run's own id and dates are not numbers to compare."""
    a, b = flat({k: v for k, v in new.items() if k != "run"}), flat({k: v for k, v in old.items() if k != "run"})
    return [(k, a.get(k), b.get(k)) for k in [*a, *(k for k in b if k not in a)]]
