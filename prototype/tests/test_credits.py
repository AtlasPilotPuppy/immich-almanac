"""Whoever starts something pays for it; who has not enough asks; runs take turns."""
from types import SimpleNamespace

import pytest

from almanac import credits, instance, lend, watch, work, worker
from almanac.jobs import Job, NotReady, Queue
from almanac.ledger import BUDGET, CREDITS, BudgetExceeded, Ledger
from almanac.web import People, Site
from almanac.web.admin import Admin
from test_pipeline import world  # noqa: F401
from test_work import All, admin, scope, turn  # noqa: F401


@pytest.fixture
def family(world, admin):  # noqa: F811
    """a set the page up; b and c may come in and have nothing."""
    world.conn.execute("DELETE FROM almanac.money")
    for u in (world.b, world.c):
        world.conn.execute("INSERT INTO almanac.access (user_id, allowed_by) VALUES (%s,%s)", (u, world.a))
    may = [str(u) for u in (world.a, world.b, world.c)]
    access = SimpleNamespace(first=world.a, allowed=lambda: may, may=lambda u: str(u) in may, address=lambda: "")
    pages = People(world.pipe, access)
    return SimpleNamespace(a=pages.admin(world.a), b=pages.admin(world.b), c=pages.admin(world.c), pages=pages, may=may)


def asks(family, world, who="b", **more):  # noqa: F811
    """Plans a run and has it sorted."""
    page = getattr(family, who)
    family.a.home()
    page.post("run", {"do": "new", "scope": scope(world, people=[str(getattr(world, who))], **more)})
    work.tick(world.pipe)
    run = next(r for r in page.home()["runs"] if r["by"] == str(getattr(world, who)) and r["state"] == "ready")
    assert run["price"]["usd"] > 0
    return run


def call(conn, **more):
    return Ledger(conn).reserve(more.pop("budget", 10), more.pop("usd", 0.1), cache_key="k", tier="score", model="x", owner_ids=[], **more)


def job(conn, payer):
    return conn.execute("INSERT INTO almanac.job (kind, key, payer) VALUES ('caption', gen_random_uuid()::text, %s) RETURNING id", (payer,)).fetchone()[0]


def test_who_manages_and_who_says_so(world, family):  # noqa: F811
    home = family.a.home()["money"]
    assert home["manager"] and home["names"] and home["left"] == 50
    mine = family.b.home()["money"]
    assert not mine["manager"] and mine["left"] == 0 and [p["id"] for p in family.b.money()["people"]] == [str(world.b)]
    for path, body in (("credits", {"do": "give", "users": [str(world.b)], "usd": 5}), ("credits", {"do": "manage", "user": str(world.b), "on": True}), ("spending", {"budget": 99, "auto": None}), ("start", {"start": "2020-01-01"}),
                       ("credits", {"do": "mails", "user": str(world.c), "on": False})):
        with pytest.raises(ValueError):
            family.b.post(path, body)
    family.a.post("credits", {"do": "manage", "user": str(world.b), "on": True})
    assert family.b.home()["money"]["left"] == 50
    with pytest.raises(ValueError):  # a manager manages, but names no other
        family.b.post("credits", {"do": "manage", "user": str(world.c), "on": True})
    with pytest.raises(ValueError):
        family.a.post("credits", {"do": "manage", "user": str(world.a), "on": False})
    family.b.post("credits", {"do": "mails", "user": str(world.b), "on": False})
    assert not family.b.home()["money"]["mails"]
    # An admin of Immich manages as soon as Immich says so, and not longer.
    world.conn.execute('UPDATE public."user" SET "isAdmin"=true WHERE id=%s', (world.c,))
    family.a._synced = 0
    family.a.home()
    assert credits.manages(world.conn, world.c)
    world.conn.execute('UPDATE public."user" SET "isAdmin"=false WHERE id=%s', (world.c,))
    credits.sync(world.conn, world.pipe.db, world.a)
    assert not credits.manages(world.conn, world.c) and credits.manages(world.conn, world.a)


def test_giving_taking_back_and_every_month(world, family):  # noqa: F811
    c, both = world.conn, [str(world.b), str(world.c)]
    family.a.home()
    said = family.a.post("credits", {"do": "give", "users": both, "usd": 2, "monthly": 0.5, "note": "to begin with"})["money"]
    assert {p["id"]: (p["left"], p["monthly"]) for p in said["people"] if p["may"] and not p["manager"]} == {u: (2, 0.5) for u in both}
    assert credits.aside(c) == 4 and family.b.money()["said"][0]["note"] == "to begin with" and len(family.b.money()["said"]) == 1
    for bad in ({"users": both, "usd": -3}, {"users": [str(world.a)], "usd": 1}, {"users": [], "usd": 1}, {"users": both, "usd": True}, {"users": both, "usd": 5000}, {"users": both, "usd": 0}):
        with pytest.raises(ValueError):
            family.a.post("credits", {"do": "give", **bad})
    family.a.post("credits", {"do": "give", "users": both[:1], "usd": -1.5})
    assert credits.left(c, world.b) == 0.5
    assert credits.monthly(c) == 0  # this month has what was given
    c.execute("UPDATE almanac.money SET monthly_at = now() - interval '1 month'")
    c.execute("DELETE FROM almanac.access WHERE user_id=%s", (world.c,))
    assert credits.monthly(c) == 1 and credits.monthly(c) == 0  # once, and not for somebody who may not come in any more
    assert credits.left(c, world.b) == 1.0


def test_every_call_is_held_to_the_pool_of_who_pays(world, family):  # noqa: F811
    c = world.conn
    family.a.home()
    credits.give(c, world.a, [world.b], 0.25)
    j = job(c, world.b)
    first = call(c, job=j)
    call(c, job=j)
    with pytest.raises(NotReady):  # two are under way, and may cost less than was booked
        call(c, job=j)
    Ledger(c).settle(first, "ok", cost=0.09)
    c.execute("UPDATE almanac.model_call SET status='ok'")
    with pytest.raises(BudgetExceeded, match=CREDITS):
        call(c, job=j)
    boss = call(c, job=job(c, world.a))
    assert c.execute("SELECT payer, uncounted FROM almanac.model_call WHERE id=%s", (boss,)).fetchone() == (world.a, True)
    assert credits.left(c, world.b) == pytest.approx(0.06) and call(c)  # nobody's: as before
    c.execute("UPDATE almanac.model_call SET status='ok'")
    with pytest.raises(BudgetExceeded, match=BUDGET):
        call(c, budget=0.4, job=job(c, world.a))


def test_work_by_itself_leaves_what_people_were_given(world, family):  # noqa: F811
    c = world.conn
    family.a.home()
    credits.give(c, world.a, [world.b], 5)
    w = c.execute("INSERT INTO almanac.work (since, people, steps, look, state) VALUES ('2020-01-01', '{}', '{score}', false, 'sending') RETURNING id").fetchone()[0]
    with pytest.raises(BudgetExceeded, match=BUDGET):
        call(c, budget=5.05, work=w)
    assert call(c, budget=5.2, work=w) and call(c, budget=5.2, job=job(c, world.b))


def test_not_enough_so_a_manager_is_asked(world, family):  # noqa: F811
    model, run = All(), asks(family, world)
    go = {"id": run["id"], "limit": 1, "to": run["price"]["to"]}
    with pytest.raises(ValueError, match="approval"):
        family.b.post("run", {"do": "go", **go})
    with pytest.raises(ValueError):
        family.c.post("run", {"do": "ask", **go})  # not theirs
    family.b.post("run", {"do": "ask", **go, "note": "our summer"})
    turn(world, model)
    assert not model.asked and family.b.home()["runs"][0]["state"] == "asked" and family.a.home()["money"]["requests"] == 1
    r, = family.a.money()["requests"]
    assert (r["name"], r["usd"], r["missing"], r["note"], r["state"]) == ("Test User", 1, 1, "our summer", "open") and r["run"]["photos"]
    assert not family.c.money()["requests"]
    with pytest.raises(ValueError):
        family.c.post("credits", {"do": "answer", "id": r["id"], "yes": True})
    family.a.post("credits", {"do": "answer", "id": r["id"], "yes": True})
    with pytest.raises(ValueError):
        family.a.post("credits", {"do": "answer", "id": r["id"], "yes": True})  # once
    turn(world, model)
    now = family.b.home()
    assert now["runs"][0]["state"] == "done" and now["runs"][0]["spent"] > 0
    assert credits.balance(world.conn, world.b) == pytest.approx(1 - now["runs"][0]["spent"]) and now["money"]["given"] == 1
    assert world.conn.execute("SELECT count(*) FROM almanac.model_call WHERE payer IS DISTINCT FROM %s", (world.b,)).fetchone()[0] == 0
    assert sum(x["usd"] for x in family.b.usage()["rows"]) > 0 and not family.c.usage()["rows"]


def test_no_less_and_not_at_all(world, family):  # noqa: F811
    run = asks(family, world)
    ask = lambda: family.b.post("run", {"do": "ask", "id": run["id"], "limit": 1, "to": run["price"]["to"]})
    r = lambda: next(x for x in family.a.money()["requests"] if x["state"] == "open")
    ask()
    family.a.post("credits", {"do": "answer", "id": r()["id"], "yes": False, "note": "next month"})
    now = family.b.home()["runs"][0]
    assert now["state"] == "ready" and now["declined"] == "next month" and credits.left(world.conn, world.b) == 0
    ask()
    family.b.post("credits", {"do": "withdraw", "id": r()["id"]})
    assert family.b.home()["runs"][0]["state"] == "ready"
    ask()
    world.conn.execute("UPDATE almanac.request SET asked_at = now() - interval '31 days' WHERE state='open'")
    watch.money(world.pipe)
    assert family.b.home()["runs"][0]["state"] == "ready"
    ask()
    family.a.post("credits", {"do": "answer", "id": r()["id"], "yes": True, "usd": 0.4})
    now = family.b.home()["runs"][0]
    assert now["state"] == "sending" and now["limit"] == 0.4
    family.b.post("run", {"do": "stop", "id": run["id"]})
    assert credits.left(world.conn, world.b) == pytest.approx(0.4)  # nothing was sent, nothing is paid


def test_the_credits_run_out_on_the_way(world, family):  # noqa: F811
    model, run = All(), asks(family, world)
    credits.give(world.conn, world.a, [world.b], 1)
    family.b.post("run", {"do": "go", "id": run["id"], "limit": 1, "to": run["price"]["to"]})
    world.conn.execute("INSERT INTO almanac.credit (user_id, usd, why) VALUES (%s,-0.99,'given')", (world.b,))
    turn(world, model)
    now = family.b.home()["runs"][0]
    assert now["state"] == "paused" and now["problem"] == CREDITS
    family.b.post("run", {"do": "ask", "id": run["id"], "limit": 1, "to": run["price"]["to"]})
    r = next(x for x in family.a.money()["requests"] if x["state"] == "open")
    family.a.post("credits", {"do": "answer", "id": r["id"], "yes": True})
    turn(world, model)
    assert family.b.home()["runs"][0]["state"] == "done"


def test_whose_photos_and_how_far_back(world, family):  # noqa: F811
    instance.put(world.conn, world.a, start="2020-01-01", since="2020-01-01")
    family.a.home()
    for bad in ({"people": [str(world.a)]}, {"people": [str(world.b)], "since": "1990-01-01"}):
        with pytest.raises(ValueError):
            family.b.post("run", {"do": "new", "scope": scope(world, **bad)})
        assert family.a.post("price", scope(world, **{**bad, "since": "2020-01-01"}))
    instance.put(world.conn, world.a, auto_add=[str(world.a)])
    assert set(family.b.home()["choose"]) == {str(world.a), str(world.b)} and world.a in lend.adding(world.conn, family.b.pipe.settings)
    family.b.post("run", {"do": "new", "scope": scope(world, people=[str(world.a), str(world.b)])})
    run = work.opened(world.conn)[0]
    assert run["only_of"] == world.b
    work.tick(world.pipe)
    ours = work.roots(world.conn, run)
    assert ours and set(work.roots(world.conn, {**run, "only_of": None})) >= set(ours)
    assert all(world.b in m for m, in world.conn.execute("SELECT members FROM almanac.trip WHERE id = ANY(%s)", (ours,)))


def test_runs_take_turns(world, family):  # noqa: F811
    c = world.conn
    one, two = asks(family, world, steps=["score"]), asks(family, world, "a", steps=["score"])
    assert len(family.a.home()["runs"]) == 2 and one["id"] != two["id"]  # one that waits for its owner is in nobody's way
    credits.give(c, world.a, [world.b], 1)
    family.a.post("run", {"do": "go", "id": two["id"], "limit": 1, "to": ["p"]})
    family.b.post("run", {"do": "go", "id": one["id"], "limit": 1, "to": ["p"]})
    states = lambda: dict(c.execute("SELECT id, state FROM almanac.work").fetchall())
    assert states() == {one["id"]: "line", two["id"]: "sending"}
    seen = {r["id"]: r for r in family.b.home()["runs"]}
    assert seen[one["id"]]["place"] == 1 and set(seen[two["id"]]) == {"id", "by", "who", "state", "may", "place"} and not seen[two["id"]]["may"]
    for do in ("pause", "stop", "front"):
        with pytest.raises(ValueError):
            family.b.post("run", {"do": do, "id": two["id"]})
    family.a.post("run", {"do": "pause", "id": two["id"]})
    assert states() == {one["id"]: "sending", two["id"]: "paused"}
    family.a.post("run", {"do": "resume", "id": two["id"]})
    assert states()[two["id"]] == "line"
    turn(world, All())
    assert set(states().values()) == {"done"}


def test_a_person_goes_before_what_goes_on_by_itself(world, family):  # noqa: F811
    c, run = world.conn, asks(family, world)
    auto = c.execute("INSERT INTO almanac.work (since, people, steps, look, told, state) VALUES ('2020-01-01', %s, '{score}', false, '{p}', 'sending') RETURNING id", ([world.a],)).fetchone()[0]
    credits.give(c, world.a, [world.b], 1)
    family.b.post("run", {"do": "go", "id": run["id"], "limit": 1, "to": ["p"]})
    assert dict(c.execute("SELECT id, state FROM almanac.work").fetchall()) == {auto: "line", run["id"]: "sending"}
    assert work.by_itself(world.pipe, [world.a]) is None  # not another one meanwhile
    turn(world, All())
    assert {s for s, in c.execute("SELECT state FROM almanac.work")} == {"done"}


def test_who_waits_for_eyes_steps_aside(world, family):  # noqa: F811
    c = world.conn
    one, two = asks(family, world, look=True, steps=["label"]), asks(family, world, "a", steps=["score"])
    credits.give(c, world.a, [world.b], 1)
    family.b.post("run", {"do": "go", "id": one["id"], "limit": 1, "to": ["p"]})
    turn(world, All())
    assert work.get(c, one["id"])["state"] == "sending" and family.b.home()["runs"][-1]["to_look"]
    family.a.post("run", {"do": "go", "id": two["id"], "limit": 1, "to": ["p"]})
    turn(world, All())
    assert work.get(c, two["id"])["state"] == "done" and work.get(c, one["id"])["state"] == "sending"  # and back when it is its turn
    family.b.post("run", {"do": "go on", "id": one["id"]})
    turn(world, All())
    assert work.get(c, one["id"])["state"] == "done"


def test_words_and_scores_for_one_trip(world, family):  # noqa: F811
    c, model = world.conn, All()
    family.a.home()
    trip = world.pipe.build(world.group(), 10) and world.pipe.trips(world.group().members, "partners")[0]["id"]
    site = family.pages.site(world.b)
    ask = {"trip": trip, "to": ["p"], "what": site.state()["scoring"]["what"]}
    with pytest.raises(ValueError, match="approval"):
        site.post("score", ask)
    assert not c.execute("SELECT 1 FROM almanac.job WHERE kind='score'").fetchone() and world.pipe.payer is None
    assert site.post("score", {**ask, "ask": True, "note": "please"})["asked"]
    r, = family.a.money()["requests"]
    assert r["what"] == "score" and r["n"] and r["trip"]["id"] == trip
    family.c.home()
    family.a.post("credits", {"do": "answer", "id": r["id"], "yes": True})
    assert family.a.money()["requests"][0]["problem"] is None
    assert {p for p, in c.execute("SELECT payer FROM almanac.job WHERE kind='score'")} == {world.b}
    turn(world, model)
    assert {p for p, in c.execute("SELECT payer FROM almanac.model_call")} == {world.b} and 0 < credits.balance(c, world.b) < 0.2
    price = site.post("writing", {"trip": trip, "do": "price"})
    assert not price["missing"] and not price["need"] and not price["short"]  # nothing is labelled yet
    assert credits.need(0.02) == 0.07 and credits.need(3) == 3.3


def test_a_model_that_changed_begins_nothing(world, family):  # noqa: F811
    family.a.home()
    trip = world.pipe.build(world.group(), 10) and world.pipe.trips(world.group().members, "partners")[0]["id"]
    site = family.pages.site(world.b)
    site.post("score", {"trip": trip, "to": ["p"], "what": site.state()["scoring"]["what"], "ask": True})
    world.conn.execute("""UPDATE almanac.request SET body = jsonb_set(body, '{body,to}', '["q"]')""")
    r, = family.a.money()["requests"]
    family.a.post("credits", {"do": "answer", "id": r["id"], "yes": True})
    assert "has changed" in family.b.money()["requests"][0]["problem"] and credits.left(world.conn, world.b) > 0


def test_who_asks_last_pays(world, family):  # noqa: F811
    c = world.conn
    for payer in (world.b, world.c):
        assert Queue(c, None, payer).enqueue("caption", "x", {}, again=True)
    assert not Queue(c, None, world.c).enqueue("caption", "x", {}, again=True)
    assert c.execute("SELECT payer, count(*) OVER () FROM almanac.job").fetchone() == (world.c, 1)


def test_mails(world, family, monkeypatch):  # noqa: F811
    c, names = world.conn, world.pipe.db.user_names()
    family.a.home()
    mails = lambda: [(p["owner"], p["subject"], p["body"]) for p, in c.execute("SELECT payload FROM almanac.job WHERE kind='mail' ORDER BY id")]
    tell = lambda spent=0: credits.tell(c, names, 10, spent)
    first = credits.ask(c, world.b, "credits", 1.5, note="for\nthe holidays")
    tell()
    (to, subject, body), = mails()
    assert to == str(world.a) and "1 request" in subject and "$1.50 for credits" in body and "for the holidays" in body
    credits.ask(c, world.c, "credits", 1)
    tell()
    assert len(mails()) == 1  # an hour apart
    c.execute("UPDATE almanac.request SET mailed_at = mailed_at - interval '2 hours'")
    tell()
    assert len(mails()) == 2 and "2 requests" in mails()[1][1]
    credits.answer(c, world.a, first, True, 1, "have fun")
    tell()
    tell()
    assert len(mails()) == 3 and mails()[2][0] == str(world.b) and "have fun" in mails()[2][2]
    tell(8.5)
    tell(8.6)
    assert len(mails()) == 4 and "85%" in mails()[3][2]
    credits.mails(c, world.a, world.a, False)
    tell(10)
    assert len(mails()) == 4  # nobody wants it
    sent = []
    monkeypatch.setattr("almanac.guests.post", lambda: {"from": "x@example.test"})
    monkeypatch.setattr("almanac.guests.mail.send", lambda account, to, subject, body: sent.append((to, subject)))
    monkeypatch.setattr("almanac.guests.ImmichAPI", lambda url, key: SimpleNamespace(email=lambda: "a@example.test"))
    monkeypatch.setattr("almanac.worker.vault.key", lambda *_: "k")
    j = Queue(c).claim("mail")
    assert isinstance(j, Job)
    worker.handle(c, world.settings, {}, Queue(c), j)
    assert sent == [("a@example.test", subject)]


def test_a_budget_that_grows_by_the_month(world, family):  # noqa: F811
    from datetime import date
    now = {"budget": 10, "budget_monthly": 2, "budget_from": "2026-11-30"}
    assert [instance.grown(now, d) for d in (date(2026, 11, 30), date(2026, 12, 1), date(2027, 2, 5))] == [0, 2, 6]
    assert family.a.post("spending", {"budget": 20, "monthly": 3, "auto": None})["budget"] == 20
    world.conn.execute("""UPDATE almanac.instance SET said = said || '{"budget_from": "2020-01-15"}'""")
    home = family.a.home()
    assert home["budget"] > 200 and home["budget_monthly"] == 3
    assert family.a.post("spending", {"budget": home["budget"], "monthly": 0, "auto": None})["budget"] == home["budget"]


def test_only_a_manager_changes_what_costs_money(world, family):  # noqa: F811
    family.a.home()
    site = Site(world.pipe, world.b)
    now = site.state()["everyone"]
    with pytest.raises(ValueError, match="manager"):
        site.post("everyone", {**now, "write_every": "run", "keys": 2, "score": None})
    assert Admin(world.pipe, world.a).home()["money"]["manager"]
