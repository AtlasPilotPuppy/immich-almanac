"""Command line. Settings: --config or ALMANAC_CONFIG. Databases: ALMANAC_DSN (own schema), IMMICH_DSN (read only).

    python -m almanac migrate                      create or update the almanac schema
    python -m almanac check   --user NAME          how good the library is, and what to improve first. Free
    python -m almanac build   --user NAME          moments, trips and contact sheets. Free and local
    python -m almanac quality --user NAME          photos for you to judge, of every kind. Free and local
    python -m almanac quality --user NAME --draft  the critics fill in the scores of the photos you allowed on the page. Paid
    python -m almanac serve   --user NAME          the page: check, setup, quick look, trips
    python -m almanac watch                        everything by itself: builds what changed in Immich, for everybody who is set up
    python -m almanac work                         the worker that holds the keys
    python -m almanac benchmark RUN [--against FILE]  what a run did, cost and how good it was. Free
    python -m almanac undo    TRIP                 take back an album, if nobody has changed it
"""
from __future__ import annotations

import argparse
import ipaddress
import os
import sys
from pathlib import Path

import psycopg

from almanac import store
from almanac.config import Settings, env_secret


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="almanac", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", default=os.environ.get("ALMANAC_CONFIG", "almanac.toml"))
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("migrate", "check", "build", "quality", "serve", "watch", "work", "undo", "benchmark"):
        s = sub.add_parser(name)
        if name in ("check", "build", "quality", "serve"):
            s.add_argument("--user", required=True, help="Immich user name or id")
        if name == "build":
            s.add_argument("--sets", type=int, default=0, help="contact sheets to draw for detection; default: what the budget allows")
            s.add_argument("--trip", help="only the people of this trip")
        if name == "quality":
            s.add_argument("--draft", action="store_true", help="send the photos allowed on the page to the critics")
        if name == "serve":
            s.add_argument("--port", type=int, default=8766)
            s.add_argument("--host", default="127.0.0.1", help="any other address: people sign in with Immich, and there is no secret link")
            s.add_argument("--behind-proxy", metavar="ADDRESS", type=lambda x: x if x == "private" else str(ipaddress.ip_network(x, strict=False)),
                           help="address or network of the proxy in front, or `private` for any private address, as Immich does it, which says in X-Forwarded-For who is asking")
        if name == "watch":
            s.add_argument("--every", type=int, help="seconds between two looks for changes in Immich; default: what an admin chose on the page")
            s.add_argument("--once", action="store_true", help="one round only")
        if name == "work":
            s.add_argument("--workers", type=int, default=12)
            s.add_argument("--once", action="store_true", help="stop when nothing is ready")
        if name == "undo":
            s.add_argument("trip")
        if name == "benchmark":
            s.add_argument("run", type=int, help="number of the run")
            s.add_argument("--against", type=Path, help="what this command printed for an earlier run")
    a = p.parse_args(argv)
    settings, dsn = Settings.load(Path(a.config)), env_secret("ALMANAC_DSN")
    if a.command in ("work", "watch", "serve"):
        store.ready(dsn)
    if a.command == "work":
        from almanac import worker
        from almanac.models.chat import connect
        return worker.run(settings, dsn, connect(settings), a.workers, a.once)
    with store.connected(dsn) as conn:
        if a.command == "migrate":
            return print("applied:", ", ".join(store.migrate(conn)) or "nothing new")
        if a.command == "undo":
            from almanac.jobs import Queue
            n = conn.execute("SELECT count(*) FROM almanac.job WHERE kind='publish' AND payload->>'trip'=%s", (a.trip,)).fetchone()[0]
            Queue(conn).enqueue("publish", f"{a.trip}:{n}", {"trip": a.trip, "undo": True})
            return print("queued: the worker takes the album back, unless somebody has changed it")
        if a.command == "benchmark":
            import json

            from almanac import benchmark
            new = benchmark.of(conn, a.run)
            if not a.against:
                return print(json.dumps(new, indent=1))
            show = lambda x: "-" if x is None else f"{x:,.4g}"
            for name, now, before in benchmark.against(new, json.loads(a.against.read_text())):
                print(f"{show(before):>10} {show(now):>10}  {name}")
            return None
        from almanac import health
        from almanac.pipeline import Pipeline
        from almanac.source.db import ImmichDB
        db = ImmichDB(env_secret("IMMICH_DSN"))
        db.require_supported_version()
        if a.command == "watch":
            from almanac import watch
            return watch.run(settings, db, conn, a.every, a.once, lambda: (psycopg.connect(dsn, autocommit=True), ImmichDB(env_secret("IMMICH_DSN"))))
        names = db.user_names()
        found = [u for u, name in names.items() if a.user.casefold() in (name.casefold(), str(u))]
        if len(found) != 1:
            raise SystemExit(f"no single Immich user called {a.user!r}")
        user, pipe = found[0], Pipeline(settings, db, conn)
        if a.command == "check":
            for m in pipe.pool_members(user):
                print(health.text(names[m], pipe.health(m)), "\n")
        elif a.command == "quality":
            from almanac.quality import ask
            if a.draft:
                from almanac.models import Gateway
                from almanac.models.chat import connect
                providers = connect(settings)
                print("photos:", ask.draft(pipe, user, lambda: Gateway(settings, psycopg.connect(dsn, autocommit=True), providers)))
            else:
                print("photos and bursts to judge:", ask.prepare(pipe, user))
        elif a.command == "build" and a.trip:
            from almanac import live, watch
            print(pipe.refresh(a.trip, user, watch.people(pipe), report=print), flush=True)
            live.follow(pipe)
        elif a.command == "build":
            for g in pipe.groups_of(user):
                print(g.source, "+".join(names[m] for m in g.members), pipe.build(g, a.sets, report=print), flush=True)
            print("no longer in a trip, not to be sent:", pipe.withdraw_unlisted(user), flush=True)
        else:
            from almanac.lines import Lines
            from almanac.web import People
            from almanac.web.access import Access
            from almanac.web.app import serve
            lines, sights = Lines(dsn), ImmichDB(env_secret("IMMICH_DSN"), many=True)
            pipe = Pipeline(settings, sights, lines)
            pipe.look_again = 60
            other = Pipeline(settings, sights, lines)
            door = Access(ImmichDB(env_secret("IMMICH_DSN"), many=True), Lines(dsn, 3), user, settings.immich_url)  # nobody waits at the door for a long question of somebody else
            serve(People(pipe, door, [sys.executable, "-m", "almanac", "--config", a.config, "build"], other, settings.date_floor), a.host, a.port, proxy=a.behind_proxy)


if __name__ == "__main__":
    main()
