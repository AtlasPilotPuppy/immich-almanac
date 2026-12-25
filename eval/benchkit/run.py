"""Run arms on tasks: cached per item, bounded concurrency, hard spending cap.

    python -m benchkit.run --arms luna-decisions,glm-flash --tasks event,importance --budget 1.00
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from benchkit import DATA
from benchkit.arms import Arm, body, parse
from benchkit.tasks import TASKS

RESULTS = DATA / "results"


PRICES: dict[str, tuple[float, float]] = {}  # by model id, for routers that choose the model themselves


def load_arms(path=Path(__file__).resolve().parents[1] / "arms.toml") -> dict[str, Arm]:
    raw = tomllib.loads(path.read_text())
    out = {}
    PRICES.update({a["model"].rsplit("/", 1)[-1]: (a["usd_in"], a.get("usd_out", 0.0))
                   for a in raw["arm"].values() if a["model"] != "auto"})
    for name, a in raw["arm"].items():
        host = raw["host"][a["host"]]
        extra = {**host.get("extra", {}), **a.get("extra", {})}
        out[name] = Arm(name, a.get("wire", host.get("wire")), a.get("url", host.get("url")), host["key_env"],
                        a["model"], a["usd_in"], a.get("usd_out", 0.0), a.get("images", True), tuple(extra.items()))
    return out


class Budget:
    """Books a worst case before each call, then corrects it."""

    def __init__(self, cap, spent=0.0):
        self.cap, self.spent, self.lock = cap, spent, threading.Lock()

    def book(self, amount) -> bool:
        with self.lock:
            if self.spent + amount > self.cap:
                return False
            self.spent += amount
            return True

    def correct(self, booked, actual):
        with self.lock:
            self.spent += actual - booked


def call(client, arm, item, retries=5, sleep=time.sleep) -> dict:
    key = os.environ[arm.key_env].strip()
    start = time.monotonic()
    for attempt in range(retries + 1):
        r = client.post(arm.url, json=body(arm, item), headers={"Authorization": f"Bearer {key}"})
        if r.status_code not in (429, 503) or attempt == retries:
            break
        try:
            wait = float(r.headers["retry-after"])
        except (KeyError, ValueError):
            wait = 2.0 ** attempt
        sleep(min(wait, 60))
        start = time.monotonic()
    if r.status_code != 200:
        # The provider's message only: request headers hold the key and are never recorded.
        return {"error": f"HTTP {r.status_code}", "detail": r.text[:300].replace(key, "[key]"), "usd": 0.0}
    row = {"seconds": round(time.monotonic() - start, 3)}
    data = r.json()
    try:
        answers, tin, tout, cost = parse(arm, item, data)
        row["answers"] = answers
    except (KeyError, ValueError, TypeError, IndexError) as e:
        usage = data.get("usage") or {}
        tin = usage.get("prompt_tokens", usage.get("input_tokens", 0))
        tout, cost = usage.get("completion_tokens", 0), usage.get("cost")
        row["error"] = f"unusable answer: {type(e).__name__}"
    price_in, price_out = arm.usd_in, arm.usd_out
    if arm.model == "auto":  # unknown model: keep the arm's worst-case price
        row["served"] = str(data.get("model"))[:100]
        price_in, price_out = PRICES.get(row["served"].rsplit("/", 1)[-1], (price_in, price_out))
    row.update(tokens_in=tin, tokens_out=tout,
               usd=cost if cost is not None else (tin * price_in + tout * price_out) / 1e6)
    return row


def run(arm, task, budget, limit=None, workers=8, client=None):
    path = RESULTS / f"{arm.name}__{task}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if path.exists():
        done = {r["id"] for r in map(json.loads, path.read_text().splitlines()) if "answers" in r}
    items = list(TASKS[task]())[:limit]
    if not arm.images and any(i.images for i in items):
        return print(f"skip {arm.name}/{task}: text-only model")
    todo = [i for i in items if i.id not in done]
    worst = (6000 * arm.usd_in + 3000 * arm.usd_out) / 1e6
    client = client or httpx.Client(timeout=180)
    lock, stats = threading.Lock(), {"ok": 0, "error": 0, "stopped": 0, "usd": 0.0}

    def one(item):
        if stats["error"] >= 10 and stats["ok"] == 0 or not budget.book(worst):
            stats["stopped"] += 1
            return
        try:
            row = call(client, arm, item)
        except httpx.HTTPError as e:  # may have been billed, so the booking stands
            row = {"error": type(e).__name__, "usd": worst}
        budget.correct(worst, row["usd"])
        with lock:
            stats["ok" if "answers" in row else "error"] += 1
            stats["usd"] += row["usd"]
            with path.open("a") as f:
                f.write(json.dumps({"id": item.id, "meta": item.meta, **row}) + "\n")

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, todo))
    print(f"{arm.name:24} {task:20} cached {len(items) - len(todo):4} ok {stats['ok']:4} "
          f"errors {stats['error']:3} stopped {stats['stopped']:3} ${stats['usd']:.4f}", flush=True)


def spent_so_far():
    """Everything ever recorded, so the cap covers all runs together."""
    return sum(json.loads(line).get("usd") or 0.0 for f in RESULTS.rglob("*.jsonl") for line in f.open())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--arms", required=True)
    p.add_argument("--tasks", required=True)
    p.add_argument("--budget", type=float, required=True, help="USD cap for all runs together")
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    arms, budget = load_arms(), Budget(a.budget, spent_so_far())
    names = list(arms) if a.arms == "all" else a.arms.split(",")
    ready = [n for n in names if os.environ.get(arms[n].key_env)]
    print("no key for:", sorted(set(names) - set(ready)) or "none")

    def everything(name):
        for task in a.tasks.split(","):
            run(arms[name], task, budget, a.limit)
    with ThreadPoolExecutor(max(len(ready), 1)) as pool:  # arms wait on different models, so run together
        list(pool.map(everything, ready))
    print(f"spent in all runs: ${budget.spent:.4f} of ${a.budget:.2f}")


if __name__ == "__main__":
    main()
