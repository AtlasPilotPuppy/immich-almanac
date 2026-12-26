"""Score cached results against human labels, with 95% bootstrap intervals."""
from __future__ import annotations

import json
from collections import defaultdict

import numpy as np

from benchkit import DATA


def ranks(x):
    x = np.asarray(x, float)
    order, out = np.argsort(x), np.empty(len(x))
    out[order] = np.arange(len(x))
    for v in np.unique(x):
        out[x == v] = out[x == v].mean()
    return out


def spearman(a, b):
    a, b = ranks(a), ranks(b)
    return 0.0 if a.std() == 0 or b.std() == 0 else float(np.corrcoef(a, b)[0, 1])


def pick_quality(score, human, k=4):
    """0 = no better than random picks, 1 = the best possible k. Ties count as their average."""
    score, human = np.asarray(score, float), np.asarray(human, float)
    cut = np.sort(score)[-k]
    sure, tied = score > cut, score == cut
    got = (human[sure].sum() + (k - sure.sum()) * human[tied].mean()) / k
    best = np.sort(human)[-k:].mean()
    return 0.0 if best == human.mean() else float((got - human.mean()) / (best - human.mean()))


def auc(score, positive):
    r, positive = ranks(score), np.asarray(positive, bool)
    n, m = positive.sum(), (~positive).sum()
    return float((r[positive].sum() - n * (n - 1) / 2) / (n * m))


def bradley_terry(ids, wins, sweeps=200, prior=0.5):
    """Strengths from {(winner, loser): count}. Same idea as Winnow's ranking.py (MIT), own code."""
    s = {i: 1.0 for i in ids}
    won, met = defaultdict(float), defaultdict(float)
    for (a, b), n in wins.items():
        won[a] += n
        met[frozenset((a, b))] += n
    for _ in range(sweeps):
        s = {i: (won[i] + prior) / (2 * prior / (s[i] + 1) + sum(
            n / (s[i] + s[next(iter(p - {i}))]) for p, n in met.items() if i in p)) for i in ids}
    return s


def boot(values, statistic=np.mean, n=1000):
    values, rng = np.asarray(values), np.random.default_rng(0)
    draws = [statistic(values[rng.integers(0, len(values), len(values))]) for _ in range(n)]
    return float(statistic(values)), *map(float, np.percentile(draws, [2.5, 97.5]))


def _read(path):
    rows = {}
    for r in map(json.loads, path.read_text().splitlines()):
        if "answers" in r or r["id"] not in rows:
            rows[r["id"]] = r
    return rows


def _albums(rows, key):
    out = defaultdict(list)
    for r in rows:
        if r["answers"].get(key):
            out[r["meta"]["album"]].append((r["id"], r["answers"][key]["value"], r["meta"]["human"]))
    return out


def top(row):
    answer = row["answers"]["event"]
    return max(answer, key=answer.get) if answer else None


def agreement(answer, truth):
    """F1 between the options a model ticked and the ones a person ticked. Both empty is agreement."""
    said, truth = {k for k, p in (answer or {}).items() if p >= 0.5}, set(truth)
    return 1.0 if not said and not truth else 2 * len(said & truth) / (len(said) + len(truth))


def two_layers(groups, specifics):
    """End to end: layer 1 must find the group, then layer 2 the activity in it."""
    second = {r["id"]: r for r in specifics}
    out = {}
    for r in groups:
        if any(not x.endswith("/") for x in r["meta"]["labels"]):
            follow = second.get(f"{r['id']}/{top(r)}")
            out[r["id"]] = float(follow is not None and top(follow) in r["meta"]["labels"])
    return out


def per_unit(task, rows):
    """One number per independent unit (album or photo), so arms can be compared in pairs."""
    if task.startswith(("family_flat", "family_group", "family_specific")):
        truth = "groups" if task.startswith("family_group") else "labels"
        sure = [r for r in rows if truth == "groups" or any(not x.endswith("/") for x in r["meta"]["labels"])]
        return {r["id"]: float(top(r) in r["meta"][truth]) for r in sure}
    task = task.removeprefix("family_")
    if task.startswith("event"):
        return {r["id"]: float(bool(r["answers"]["event"]) and
                               max(r["answers"]["event"], key=r["answers"]["event"].get) in r["meta"]["labels"])
                for r in rows}
    if task.startswith("importance"):
        return {a: pick_quality([s for _, s, _ in v], [h for *_, h in v])
                for a, v in _albums(rows, "importance").items() if len(v) >= 8}
    if task == "rank_sets":
        human = {k: h for r in rows for k, h in zip(r["meta"]["group"], r["meta"]["human"])}
        wins, ids = defaultdict(lambda: defaultdict(float)), defaultdict(set)
        for r in rows:
            group, album = r["meta"]["group"], r["meta"]["album"]
            best, worst = (r["answers"][q] and int(max(r["answers"][q], key=r["answers"][q].get)) - 1
                           for q in ("best", "worst"))
            ids[album].update(group)
            for i, k in enumerate(group):
                if best is not None and i != best:
                    wins[album][group[best], k] += 1
                if worst is not None and i != worst and i != best:
                    wins[album][k, group[worst]] += 1
        out = {}
        for album, members in ids.items():
            s = bradley_terry(sorted(members), wins[album])
            out[album] = pick_quality([s[k] for k in s], [human[k] for k in s])
        return out
    return {}


def main():
    table, units = defaultdict(list), defaultdict(dict)
    for path in sorted((DATA / "results").glob("*.jsonl")):
        arm, task = path.stem.split("__")
        allrows = list(_read(path).values())
        rows = [r for r in allrows if "answers" in r]
        if not rows:
            table[task].append((-9, f"{arm:24} no usable answers; {len(allrows)} errors, first: {allrows[0].get('error')}"))
            continue
        if task.startswith(("family_facets", "family_suggest", "family_full")):
            for facet in rows[0]["answers"]:
                got = {r["id"]: agreement(r["answers"][facet], r["meta"]["truth"].get(facet, [])) for r in rows
                       if facet in r["meta"]["truth"]}  # a dimension the person skipped is not scored
                if not got:
                    continue
                v = boot(list(got.values()))
                units[f"{task} {facet}"][arm] = got
                table[f"{task} {facet}"].append((v[0], f"{arm:24} {v[0]:6.2f} [{v[1]:.2f}, {v[2]:.2f}]  "
                                                 f"${1000 * np.mean([r['usd'] for r in rows]):.3f}/1k for all n={len(got)}"))
            continue
        if task == "quality":
            pairs = np.array([(r["answers"]["quality"]["value"], r["meta"]["human"]) for r in rows if r["answers"]["quality"]])
            worst = np.percentile(pairs[:, 1], 20)
            value = boot(pairs, lambda p: spearman(p[:, 0], p[:, 1]), 300)
            more = f"worst-20% AUC {auc(-pairs[:, 0], pairs[:, 1] <= worst):.2f}"
        else:
            value, more = boot(list(per_unit(task, rows).values())), ""
        secs = [r["seconds"] for r in rows if "seconds" in r]
        speed = f"p50 {np.median(secs):.1f}s" if secs else ""
        if task != "quality" and len(rows) == len(allrows):
            units[task][arm] = per_unit(task, rows)
        if task.startswith("family_flat"):
            more = f"right group {np.mean([(top(r) or '').split('/')[0] in r['meta']['groups'] for r in rows]):.2f}"
        table[task].append((value[0], f"{arm:24} {value[0]:6.2f} [{value[1]:.2f}, {value[2]:.2f}]  "
                            f"${1000 * np.mean([r['usd'] for r in rows]):.3f}/1k  {speed:9} n={len(rows):4} "
                            f"err={len(allrows) - len(rows):3} {more}"))
    for path in sorted((DATA / "results").glob("*__family_group*.jsonl")):
        other = path.with_name(path.name.replace("family_group", "family_specific"))
        if other.exists():
            arm, task = path.stem.split("__")
            pair = [[r for r in _read(p).values() if "answers" in r] for p in (path, other)]
            name = task.replace("family_group", "family_two_layers")
            units[name][arm] = two_layers(*pair)
            v = boot(list(units[name][arm].values()))
            cost = 1000 * sum(np.mean([r["usd"] for r in rows]) for rows in pair)
            table[name].append((v[0], f"{arm:24} {v[0]:6.2f} [{v[1]:.2f}, {v[2]:.2f}]  ${cost:.3f}/1k"))
    title = {t: "agreement with the person, 0 to 1" for t in table if t.startswith(("family_facets", "family_suggest", "family_full"))}
    title |= {t: "accuracy" for t in table if "event" in t or t.startswith(("family_flat", "family_group", "family_spec", "family_two"))} | {"quality": "rank correlation with humans"}
    for task, lines in table.items():
        print(f"\n## {task} ({title.get(task, 'pick quality: 0 random, 1 best possible')})")
        for _, line in sorted(lines, reverse=True):
            print(line)
        most = max((len(u) for u in units[task].values()), default=0)
        full = {arm: u for arm, u in units[task].items() if len(u) == most}
        if len(full) > 1:  # difference to the best arm on the very same albums
            best = max(full, key=lambda arm: np.mean(list(full[arm].values())))
            for arm in full:
                d = boot([full[best][k] - full[arm][k] for k in full[best] if k in full[arm]])
                if d[1] > 0:
                    print(f"  clearly behind {best}: {arm} by {d[0]:.2f} [{d[1]:.2f}, {d[2]:.2f}]")


if __name__ == "__main__":
    main()
