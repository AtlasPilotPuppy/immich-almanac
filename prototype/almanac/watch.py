"""The pipeline by itself: look for changes in Immich, build what changed, pass new photos on to the worker, and choose again when their
scores are in. Everything that costs money needs a yes given before, in "About you" or on the page, and stays within the budget.
Albums are proposals until a person makes them."""
from __future__ import annotations

import time

from almanac import instance, profile
from almanac.pipeline import Pipeline
from almanac.quality import score

LOOK = 60  # seconds between looks at what waits for the worker, and at new scores


def people(pipe) -> list:
    """Those who have been through the setup page, or everybody if an admin said so. Otherwise nobody's library is worked on unasked."""
    return [u for u in pipe.db.user_names() if pipe.settings.everybody or profile.load(pipe.conn, u).done]


def build(pipe, report=print) -> int:
    """Bring the trips of everybody up to date whose photos, or those they share, changed since. Free, apart from what somebody said yes to."""
    due, state = {}, {}
    for u in people(pipe):
        state[u] = pipe.db.state(sorted({u, *(o for g in pipe.groups_of(u) for o in g.contributors)}), pipe.settings.date_floor)
        row = pipe.conn.execute("SELECT state FROM almanac.watched WHERE user_id=%s", (u,)).fetchone()
        if not row or row[0] != state[u]:
            due |= {(g.source, g.members, g.pool): g for g in pipe.groups_of(u)}
        else:
            state.pop(u)
    for g in due.values():
        report(g.source, len(g.members), pipe.build(g, 0))
    if new := score.gather(pipe, people(pipe)):
        report("photos to score:", new)
    for u, now in state.items():
        pipe.withdraw_unlisted(u)
        pipe.conn.execute("INSERT INTO almanac.watched (user_id, state) VALUES (%s,%s) ON CONFLICT (user_id) DO UPDATE SET state=excluded.state, at=now()", (u, now))
    return len(due)


def look(pipe) -> None:
    """Between two builds: what waits is still shared and not held back, and new scores are used."""
    for u in people(pipe):
        pipe.recheck(u)
        score.use(pipe, u)


def run(settings, db, conn, every: int | None = None, once: bool = False) -> None:
    """every: seconds between two looks for changes; None: as an admin chose on the page, 12 hours if nobody did."""
    while True:
        pipe, began = Pipeline(settings, db, conn), time.monotonic()  # a new one each time: it remembers libraries
        build(pipe)
        look(pipe)
        while not once and time.monotonic() - began < (every or instance.over(settings, conn).every_hours * 3600):
            time.sleep(LOOK)
            look(pipe)
        if once:
            return
