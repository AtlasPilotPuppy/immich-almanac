"""Runs: sorted first, a price, a yes, a limit; and nothing that costs money without one."""
import json
from dataclasses import replace
from datetime import date

import pytest

from almanac import benchmark, choose, compose, instance, profile, watch, work, worker
from almanac.jobs import Queue
from almanac.ledger import LIMIT, Ledger
from almanac.models import Reply, RequestRejected
from almanac.quality import ask
from almanac.web.admin import Admin
from test_captions import Writer
from test_pipeline import world  # noqa: F401
from test_score import burst


class All(Writer):
    """Scores, labels and writes."""

    def complete(self, model, request):
        if request.tier != "score":
            return super().complete(model, request)
        self.asked.append((model.id, request))
        return Reply(json.dumps({"kind": "candid", "expresses": ["nothing"], "feeling": 3, "score": 6}), 1000, 10)


@pytest.fixture
def admin(world, monkeypatch):  # noqa: F811
    monkeypatch.setitem(choose.RULES, "send", 0)
    models = {m: replace(world.settings.models["x"], id=m) for m in ("x", "y", "mid", "top")}
    world.settings = world.pipe.settings = replace(world.settings, models=models, critics=["x"], writers={"occasion": ["mid"], "photo": ["top"], "album": ["top"]}, budget_usd=50.0)
    burst(world)
    instance.save(world.conn, world.settings, world.a, {"cloud": True, "everybody": True, "every_hours": 12, "score": {"to": ["p"], "what": ask.WHAT}}, lambda *_: True)
    return Admin(world.pipe, world.a)


def scope(world, **more):  # noqa: F811
    return {"since": "2020-01-01", "until": None, "people": [str(world.a), str(world.b)], "steps": ["score", "label", "write"], "way": "now", "look": False, **more}


def turn(world, model, rounds=400):  # noqa: F811
    """Runner and worker by turns, until neither has anything left."""
    queue = Queue(world.conn)
    for _ in range(rounds):
        moved = work.tick(world.pipe)
        world.conn.execute("UPDATE almanac.job SET run_after=now() WHERE state='queued'")
        job = next((j for k in ("score", "detect", "caption", "weigh") if (j := queue.claim(k))), None)
        if job:
            worker.handle(world.conn, world.settings, {"p": model}, queue, job)
        elif not moved:
            return


def begun(world, admin, limit=20, **more):  # noqa: F811
    admin.post("run", {"do": "new", "scope": scope(world, **more)})
    turn(world, All())
    run = admin.home()["runs"][0]
    assert run["state"] == "ready"
    if limit:
        admin.post("run", {"do": "go", "id": run["id"], "limit": limit, "to": run["price"]["to"]})
    return run


def test_from_the_page_to_the_words_of_an_album(world, admin):  # noqa: F811
    model = All()
    run = begun(world, admin, limit=None)
    turn(world, model)
    assert not model.asked and not Ledger(world.conn).spent()  # the price is there, and nobody has said yes
    assert run["price"]["exact"] and run["price"]["usd"] > 0 and {r["step"] for r in run["price"]["rows"]} == set(work.STEPS)
    for bad in ({"limit": 20, "to": ["q"]}, {"limit": 0, "to": ["p"]}, {"limit": True, "to": ["p"]}, {"to": ["p"]}):
        with pytest.raises(ValueError):
            admin.post("run", {"do": "go", "id": run["id"], **bad})
    with pytest.raises(ValueError):
        admin.post("run", {"do": "new", "scope": scope(world)})  # one at a time
    admin.post("run", {"do": "go", "id": run["id"], "limit": 20, "to": ["p"]})
    turn(world, model)
    now = admin.home()["runs"][0]
    assert now["state"] == "done" and all(s["laid"] and s["of"] == s["done"] > 0 and not s["failed"] for s in now["steps"]), [(s["step"], s["of"], s["done"], s["failed"]) for s in now["steps"]] + world.conn.execute("SELECT kind, last_error FROM almanac.job WHERE state <> 'done'").fetchall()
    tiers = [r.tier for _, r in model.asked]
    assert tiers.index("detect") > max(i for i, t in enumerate(tiers) if t == "score") and tiers.index("occasion") > max(i for i, t in enumerate(tiers) if t == "detect")
    assert 0 < now["spent"] == pytest.approx(Ledger(world.conn).spent()) and world.conn.execute("SELECT count(*) FROM almanac.model_call WHERE work_id IS NULL").fetchone()[0] == 0
    n = next(r["n"] for r in run["price"]["rows"] if r["step"] == "score")
    assert now["steps"][0]["done"] == n >= tiers.count("score")  # as many as the page said; the same picture is never paid for twice
    again = begun(world, admin, limit=None)
    assert "score" not in {r["step"] for r in again["price"]["rows"]} and "label" not in {r["step"] for r in again["price"]["rows"]}  # only what is new


def test_a_run_stops_at_its_limit_and_goes_on_with_more(world, admin):  # noqa: F811
    model = All()
    run = begun(world, admin, limit=0.01)
    turn(world, model)
    now = admin.home()["runs"][0]
    assert now["state"] == "paused" and now["problem"] == LIMIT and now["spent"] <= 0.01
    n = len(model.asked)
    turn(world, model)
    assert len(model.asked) == n
    with pytest.raises(ValueError):
        admin.post("run", {"do": "resume", "id": run["id"], "limit": -1})
    admin.post("run", {"do": "resume", "id": run["id"], "limit": 20})
    turn(world, model)
    assert admin.home()["runs"][0]["state"] == "done" and len(model.asked) > n


def test_pause_and_stop_hold_the_worker_too(world, admin):  # noqa: F811
    model, queue = All(), Queue(world.conn)
    run = begun(world, admin)
    work.tick(world.pipe)
    assert queue.counts("score")["queued"] > 1
    admin.post("run", {"do": "pause", "id": run["id"]})
    assert queue.claim("score") is None
    admin.post("run", {"do": "resume", "id": run["id"]})
    job = queue.claim("score")
    admin.post("run", {"do": "pause", "id": run["id"]})
    worker.handle(world.conn, world.settings, {"p": model}, queue, job)  # taken just before: it asks the ledger once more
    assert not model.asked and queue.counts("score").get("done", 0) == 0
    admin.post("run", {"do": "stop", "id": run["id"]})
    turn(world, model)
    assert not model.asked and not queue.counts("score").get("queued") and world.conn.execute("SELECT count(*) FROM almanac.photo_score").fetchone()[0] == 0
    with pytest.raises(ValueError):
        admin.post("run", {"do": "resume", "id": run["id"]})
    assert begun(world, admin, limit=None)["price"]["usd"] == pytest.approx(run["price"]["usd"])  # what was not sent can be asked for again


def test_a_look_first_keeps_the_sheets_until_somebody_has_looked(world, admin):  # noqa: F811
    from almanac.web import Site
    model = All()
    run = begun(world, admin, look=True, steps=["label"])
    turn(world, model)
    now = admin.home()["runs"][0]
    assert now["state"] == "sending" and now["to_look"] > 1 and not model.asked
    site = Site(world.pipe, world.a)
    first = site.sets()[0]
    site.post("look", {"allow": {first["id"]: first["sha"]}, "refuse": [], "to": ["p"]})
    turn(world, model)
    assert {r.tier for _, r in model.asked} == {"detect"} and admin.home()["runs"][0]["state"] == "sending"
    n = len(model.asked)
    admin.post("run", {"do": "go on", "id": run["id"]})
    turn(world, model)
    assert admin.home()["runs"][0]["state"] == "done" and len(model.asked) == n


def test_only_the_people_and_the_days_that_were_asked_for(world, admin):  # noqa: F811
    model = All()
    run = begun(world, admin, people=[str(world.a)], steps=["score", "label"])
    turn(world, model)
    whose = {o for r in world.conn.execute("SELECT owner_ids FROM almanac.model_call WHERE work_id=%s", (run["id"],)) for o in r[0]}
    assert whose == {world.a}
    early = begun(world, admin, limit=None, until="2021-01-01")
    assert not early["price"]["rows"] and not early["price"]["trips"]
    admin.post("run", {"do": "stop", "id": early["id"]})
    profile.save(world.conn, world.b, profile.Profile(consent=False))
    begun(world, admin, steps=["score", "label"])
    asked = len(model.asked)
    turn(world, model)
    assert len(model.asked) == asked  # a no holds, whatever an admin asks for


def test_what_changed_under_a_run_is_written_by_the_same_run(world, admin):  # noqa: F811
    c, model = world.conn, All()
    begun(world, admin)
    broken = []

    class Meanwhile(All):
        def complete(self, m, request):  # the first text is asked for: the picture of another one is drawn anew now
            if request.tier == "occasion" and not broken:
                broken.extend(i for i, in c.execute("UPDATE almanac.caption SET sha=repeat('0',64) WHERE id = (SELECT payload->>'caption' FROM almanac.job j JOIN almanac.caption x ON x.id = payload->>'caption' "
                                                    "WHERE j.kind='caption' AND j.state='queued' AND x.kind='occasion' ORDER BY 1 LIMIT 1) RETURNING id"))
            return super().complete(m, request)
    turn(world, Meanwhile())
    run = admin.home()["runs"][0]
    assert broken and run["state"] == "done" and run["still"] is None
    assert not c.execute("SELECT 1 FROM almanac.caption WHERE stopped IS NOT NULL").fetchall()
    assert c.execute("SELECT count(*) FROM almanac.caption x WHERE NOT EXISTS (SELECT 1 FROM almanac.caption_text t WHERE t.caption_id = x.id)").fetchone()[0] == 0
    assert work.get(c, run["id"])["done"]["again"] == 1


def test_a_run_that_can_never_finish_a_text_ends_all_the_same(world, admin, monkeypatch):  # noqa: F811
    begun(world, admin)
    real = worker.stopped
    monkeypatch.setattr(worker, "stopped", lambda conn, settings, moments, *a: "redrawn" if len(a) and conn.execute("SELECT 1 FROM almanac.job WHERE kind='caption' AND state='running'").fetchone() else real(conn, settings, moments, *a))
    turn(world, All())
    run = admin.home()["runs"][0]
    assert run["state"] == "done" and work.get(world.conn, run["id"])["done"]["again"] == work.AGAIN


def test_a_run_that_stands_still_says_so_once(world, admin):  # noqa: F811
    c = world.conn
    run = begun(world, admin)
    for _ in range(3):
        work.tick(world.pipe)
    mails = lambda: [p["subject"] for p, in c.execute("SELECT payload FROM almanac.job WHERE kind='mail' ORDER BY id")]
    work.tell(c)
    assert c.execute("SELECT 1 FROM almanac.job WHERE work_id=%s AND state='queued'", (run["id"],)).fetchone() and admin.home()["runs"][0]["still"] is None and not mails()
    c.execute("UPDATE almanac.job SET last_error='nobody comes' WHERE work_id=%s", (run["id"],))
    c.execute("UPDATE almanac.work SET went_at=now()-interval '1 hour', lined_at=now()-interval '1 hour', done=jsonb_set(done, '{laid}', (SELECT jsonb_object_agg(k, v || '{\"at\": 0}') FROM jsonb_each(done->'laid') x(k, v))) WHERE id=%s", (run["id"],))
    still = admin.home()["runs"][0]["still"]
    assert still["why"] == "nobody comes" and still["waiting"] and work.stuck(c), "new photos are sorted all the same"
    work.tell(c), work.tell(c)
    assert mails() == ["Almanac: a run stands still"]
    c.execute("UPDATE almanac.work SET state='paused', problem='the disk is full'")
    work.tell(c)
    assert mails()[1:] == ["Almanac: a run is paused"] and admin.home()["runs"][0]["still"] is None
    c.execute("UPDATE almanac.work SET problem=NULL, lined_at=now()")
    work.tell(c)
    assert len(mails()) == 2, "somebody paused it: they know"


def test_nothing_starts_by_itself_unless_an_admin_said_so(world, admin, monkeypatch):  # noqa: F811
    monkeypatch.setattr(watch, "Pipeline", lambda *_: world.pipe)
    monkeypatch.setattr(world.pipe, "anew", lambda: world.pipe)
    model = All()
    watch.run(world.settings, world.pipe.db, world.conn, once=True)
    assert not work.shown(world.pipe) and not world.conn.execute("SELECT 1 FROM almanac.job LIMIT 1").fetchone()
    auto = {"usd": 5, "to": ["p"], "unseen": True, "since": "2020-01-01"}
    for bad in ({**auto, "to": ["q"]}, {**auto, "unseen": None}, {**auto, "usd": -1}, {"usd": 5}, {**auto, "since": "soon"}):
        with pytest.raises(ValueError):
            admin.post("spending", {"budget": 50, "auto": bad})
    admin.post("spending", {"budget": 50, "auto": auto})
    instance.put(world.conn, world.a, least=1)
    watch.run(world.settings, world.pipe.db, world.conn, once=True)
    turn(world, model)
    run = work.shown(world.pipe)[0]
    assert run["by"] is None and run["state"] == "done" and run["limit"] <= 5 and {r.tier for _, r in model.asked} >= {"score", "detect", "occasion"}


def test_the_admin_page_shows_counts_and_the_budget_can_be_changed(world, admin):  # noqa: F811
    home = admin.home()
    assert not home["services"]["worker"]["ok"] and home["budget"] == 50
    work.alive(world.conn, "worker", {"providers": ["p"]})
    assert admin.home()["services"]["worker"]["ok"] and admin.home()["services"]["worker"]["providers"] == ["p"]
    assert admin.post("spending", {"budget": 3, "auto": None})["budget"] == 3
    assert instance.over(world.settings, world.conn).budget_usd == 3 and instance.over(world.settings, world.conn).everybody  # the other choices stay
    rough = admin.post("price", scope(world))
    assert rough["unsorted"] == rough["images"] > 0 and not rough["exact"]
    them = {p["id"]: p for p in admin.people()}
    assert them[str(world.a)]["images"] > 5 and them[str(world.a)]["sorted"] is None and json.dumps(list(them.values()))
    for bad in ({"since": "2023-01-01", "until": "2022-01-01"}, {"people": []}, {"steps": ["print"]}, {"look": None}, {"way": "later"}):
        with pytest.raises(ValueError):
            admin.post("run", {"do": "new", "scope": scope(world, **bad)})


def test_photos_dated_by_their_copy_count_in_the_year_they_are_from(world, admin):  # noqa: F811
    from almanac.moments import origin
    world.pipe.build_moments(world.a)
    named, bare = [a for a, in world.conn.execute("SELECT x.asset_id FROM almanac.moment_asset x JOIN almanac.moment m ON m.id = x.moment_id WHERE m.owner_id=%s LIMIT 2", (world.a,))]
    world.conn.execute('UPDATE public.asset SET "originalFileName"=\'IMG-20130605-WA0001.jpg\' WHERE id=%s', (named,))
    world.conn.execute("UPDATE almanac.moment_asset SET left_out=%s WHERE asset_id = ANY(%s)", (origin.MISDATED, [named, bare]))
    me = next(p for p in admin.people() if p["id"] == str(world.a))
    n = admin.counted()["n"][str(world.a)]
    assert n["all"]["2013"] == n["misdated"]["2013"] == 1 and n["all"][""] == n["misdated"][""] == 1 and me["copied"] == 2 and me["undated"] == 1
    assert sum(n["all"].values()) == me["images"] and 2013 not in me["years"]


def test_an_error_while_sorting_is_shown(world, admin, monkeypatch):  # noqa: F811
    monkeypatch.setattr(type(world.pipe), "build", lambda *a, **k: 1 / 0)
    admin.post("run", {"do": "new", "scope": scope(world)})
    assert not work.tick(world.pipe)
    run = admin.home()["runs"][0]
    assert run["state"] == "stopped" and "ZeroDivisionError" in run["problem"]


def test_a_run_pauses_when_most_answers_fail(world, admin):  # noqa: F811
    class Broken(All):
        def complete(self, model, request):
            self.asked.append((model.id, request))
            return Reply("{}", 10, 1)
    run = begun(world, admin, steps=["score"])
    turn(world, Broken(), 2000)
    now = admin.home()["runs"][0]
    assert now["state"] == "paused" and now["problem"] == "most answers failed" and now["steps"][0]["failed"] >= work.MANY
    admin.post("run", {"do": "retry", "id": run["id"]})
    admin.post("run", {"do": "resume", "id": run["id"]})
    turn(world, All())
    now = admin.home()["runs"][0]
    assert now["state"] == "done" and not now["steps"][0]["failed"]


def _sheets(world):  # noqa: F811
    return world.conn.execute("SELECT id, upload, looked_by FROM almanac.moment WHERE sheet_sha IS NOT NULL ORDER BY id").fetchall()


def test_sorting_and_drawing_release_nothing_whatever_the_settings_file_says(world, admin):  # noqa: F811
    world.settings = world.pipe.settings = replace(world.pipe.settings, look_first=False)
    begun(world, admin, limit=None)
    for g in world.pipe.groups_of(world.a):
        world.pipe.build(g, 10)
    sheets = _sheets(world)
    assert sheets and {s[1] for s in sheets} == {"waiting"} and not world.conn.execute("SELECT 1 FROM almanac.job LIMIT 1").fetchone()
    model, run = All(), admin.home()["runs"][0]
    admin.post("run", {"do": "stop", "id": run["id"]})
    begun(world, admin, look=True, steps=["label"])
    turn(world, model)
    assert not model.asked and admin.home()["runs"][0]["to_look"] and {s[1] for s in _sheets(world)} == {"waiting"}


def test_what_a_run_let_go_ends_with_it_and_a_persons_yes_does_not(world, admin):  # noqa: F811
    run = begun(world, admin, steps=["label"])
    while not world.conn.execute("SELECT 1 FROM almanac.job WHERE kind='detect'").fetchone():
        work.tick(world.pipe)
    let_go = [m for m, upload, by in _sheets(world) if upload == "allowed" and by is None]
    assert len(let_go) > 1
    seen = let_go[0]
    sha = world.conn.execute("SELECT sheet_sha FROM almanac.moment WHERE id=%s", (seen,)).fetchone()[0]
    world.pipe.look({world.a, world.b}, {seen: sha}, [], by=world.a)
    admin.post("run", {"do": "stop", "id": run["id"]})
    assert {m for m, upload, _ in _sheets(world) if upload == "allowed"} == {seen}
    # And if one was left over all the same, a run that wants a look does not take it.
    world.conn.execute("UPDATE almanac.moment SET upload='allowed', allowed_sha=sheet_sha, allowed_by=owner_id, allowed_to='{p}' WHERE id=%s", (let_go[1],))
    model = All()
    begun(world, admin, look=True, steps=["label"])
    turn(world, model)
    assert model.asked and world.conn.execute("SELECT DISTINCT moment_id FROM almanac.answer").fetchall() == [(seen,)]
    assert len({r.images[0] for _, r in model.asked}) == 1  # one sheet, whichever models read it
    assert dict((m, by) for m, _, by in _sheets(world))[seen] == world.a


def test_a_yes_for_somebody_else_holds_with_the_eyes_that_saw_it_and_for_whom_it_was_said(world, admin):  # noqa: F811
    pipe = world.pipe
    for g in pipe.groups_of(world.a):
        pipe.build(g, 10)
    theirs = {m: sha for m, sha in world.conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE sheet_sha IS NOT NULL AND owner_id=%s", (world.b,))}
    assert len(theirs) >= 1
    one = next(iter(theirs))
    row = lambda: world.conn.execute("SELECT upload, looked_by, allowed_by, allowed_to FROM almanac.moment WHERE id=%s", (one,)).fetchone()
    drop = lambda: world.conn.execute("DELETE FROM almanac.job")
    pipe.look({world.b}, {one: theirs[one]}, [], by=world.a, told=["p"])
    drop()
    pipe.look({world.b}, {one: theirs[one]}, [], told=["p"])  # as a run does it
    drop()
    assert row() == ("allowed", world.a, world.a, ["p"])
    world.conn.execute("UPDATE almanac.moment SET allowed_to='{q}' WHERE id=%s", (one,))  # it was said for somebody else
    begun(world, admin, look=True, steps=["label"], people=[str(world.b)])
    model = All()
    turn(world, model)
    assert not model.asked and row()[:2] == ("waiting", None)
    admin.post("run", {"do": "stop", "id": admin.home()["runs"][0]["id"]})
    pipe.look({world.b}, {one: theirs[one]}, [], by=world.a, told=["p"])
    drop()
    real = pipe.viewable
    pipe.viewable = lambda user, moments: set() if user == world.a else real(user, moments)  # b shares no longer
    begun(world, admin, look=True, steps=["label"], people=[str(world.b)])
    turn(world, model)
    assert not model.asked


def test_where_to_begin_is_a_choice_and_never_drops_what_is_sorted(world, admin):  # noqa: F811
    floor = lambda: instance.over(world.settings, world.conn).date_floor.isoformat()
    assert admin.home()["recent"] == world.settings.date_floor.isoformat() == floor() == "1900-01-01"  # nobody chose: everything
    assert admin.post("start", {"start": "2024-01-01"})["recent"] == floor() == "2024-01-01"  # nothing is sorted yet
    assert admin.post("start", {"start": "2023-01-01"})["recent"] == floor() == "2023-01-01"
    begun(world, admin, limit=None, since="2023-01-01", steps=["label"])
    trips = world.conn.execute("SELECT count(*) FROM almanac.trip").fetchone()[0]
    auto = {"usd": 5, "to": ["p"], "unseen": True, "since": "2023-01-01"}
    admin.post("spending", {"budget": 50, "auto": auto})
    home = admin.post("start", {"start": "2024-06-01"})
    assert home["recent"] == home["auto"]["since"] == "2024-06-01" and floor() == "2023-01-01"
    watch.build(world.pipe)
    assert trips and world.conn.execute("SELECT count(*) FROM almanac.trip").fetchone()[0] == trips
    for bad in ("soon", None, "1850-01-01", "2999-01-01"):
        with pytest.raises(ValueError):
            admin.post("start", {"start": bad})


def test_texts_from_a_sheet_that_was_drawn_anew_are_in_the_price(world, admin):  # noqa: F811
    begun(world, admin)
    turn(world, All())
    again = lambda: {r["key"]: r["n"] for r in admin.post("price", scope(world))["rows"]}
    assert not again() and world.conn.execute("SELECT count(*) FROM almanac.caption_text").fetchone()[0]
    world.conn.execute("UPDATE almanac.caption SET sheets = (SELECT jsonb_object_agg(k, '') FROM jsonb_object_keys(sheets) k)")
    assert again()["occasion"] == world.conn.execute("SELECT count(*) FROM almanac.caption WHERE kind='occasion'").fetchone()[0]


def test_a_run_can_be_held_against_an_earlier_one(world, admin):  # noqa: F811
    begun(world, admin)
    turn(world, All())
    run = world.conn.execute("SELECT max(id) FROM almanac.work").fetchone()[0]
    b = benchmark.of(world.conn, run)
    count = lambda q: world.conn.execute(q).fetchone()[0]
    assert b["cost"]["write"]["n"] == b["write"]["all"]["n"] == count("SELECT count(*) FROM almanac.caption_text") > 0
    assert b["cost"]["label"]["n"] == count("SELECT count(DISTINCT moment_id) FROM almanac.answer WHERE source <> 'person'") > 0
    assert b["cost"]["usd"] == pytest.approx(float(count("SELECT sum(cost_usd) FROM almanac.model_call")), abs=0.001)
    assert sum(x["n"] for x in b["write"]["by kind"].values()) == b["write"]["all"]["n"]
    said = json.dumps(b)
    assert not any(str(u) in said for u in (world.a, world.b)) and json.loads(said) == b  # numbers only, and it can be kept as a file
    changed = json.loads(said)
    changed["cost"]["usd"] += 1
    assert [k for k, now, before in benchmark.against(b, changed) if now != before] == ["cost / usd"]
    with pytest.raises(ValueError):
        benchmark.of(world.conn, run + 1)


def test_a_trip_that_cannot_be_prepared_is_passed_over_and_named(world, admin, monkeypatch):  # noqa: F811
    real, broken = compose.Composer.compose, []

    def fails(self, root):
        if not broken or root in broken:
            broken.append(root)
            raise KeyError("towns")
        return real(self, root)
    monkeypatch.setattr(compose.Composer, "compose", fails)
    begun(world, admin)
    turn(world, All())
    now = admin.home()["runs"][0]
    assert now["state"] == "done" and [t["trip"] for t in now["skipped"]] == broken[:1] and "towns" in now["skipped"][0]["why"] and now["skipped"][0]["title"]
    monkeypatch.setattr(compose.Composer, "compose", real)
    again = begun(world, admin)
    turn(world, All())
    assert any(r["step"] == "write" for r in again["price"]["rows"]) and not admin.home()["runs"][0]["skipped"]


def test_results_say_which_run_they_are_of_and_why_one_was_refused(world, admin):  # noqa: F811
    class Refuses(All):
        def complete(self, model, request):
            if request.tier == "detect" and model.id == "x":
                raise RequestRejected("p returned 400: invalid_prompt, no")
            return super().complete(model, request)
    begun(world, admin)
    turn(world, Refuses())
    c, run = world.conn, admin.home()["runs"][0]["id"]
    for table in ("answer", "caption_text", "photo_score"):
        assert {r for r, in c.execute(f"SELECT work_id FROM almanac.{table}")} == {run}, table
    said = c.execute("SELECT DISTINCT m.problem, j.kind FROM almanac.model_call m JOIN almanac.job j ON j.id = m.job_id WHERE m.status='failed'").fetchall()
    assert said == [("p returned 400: invalid_prompt, no", "detect")]
    assert list(benchmark.of(c, run)["why refused"]) == ["p returned 400: invalid_prompt"]


def test_an_occasion_with_other_photos_than_before_is_labelled_and_written_about_again(world, admin):  # noqa: F811
    begun(world, admin)
    turn(world, All())
    c = world.conn
    one, photo = c.execute("SELECT a.moment_id, a.asset_id FROM almanac.moment_asset a JOIN almanac.answer x USING (moment_id) WHERE a.left_out IS NULL ORDER BY a.moment_id, a.position DESC").fetchone()
    c.execute("UPDATE public.asset_file SET path='/up/gone.jpg', \"updateId\"=immich_uuid_v7() WHERE type='preview' AND \"assetId\"=%s", (photo,))
    model = All()
    run = begun(world, admin)
    n = {r["key"]: r["n"] for r in run["price"]["rows"]}
    assert n["label"] == 1 and n["occasion"] >= 1 and run["price"]["lost"] == 1
    turn(world, model)
    assert sum(r.tier == "detect" for _, r in model.asked) >= 1 and c.execute("SELECT max(work_id) FROM almanac.answer WHERE moment_id=%s", (one,)).fetchone() == (run["id"],)
    assert not begun(world, admin, limit=None)["price"]["rows"]  # and then there is nothing left


def test_measuring_is_saved_in_parts_and_gives_way_to_a_run(world, admin, monkeypatch):  # noqa: F811
    from almanac.quality import ask as measuring
    c, seen = world.conn, []
    monkeypatch.setattr(measuring, "PART", 1)
    monkeypatch.setattr(measuring, "_measure", lambda job: (job[0], {"sharp": 1.0}))
    ids = [str(x) for x in world.pipe.library(world.a).rows["id"][:3]]
    c.execute("DELETE FROM almanac.quality")
    monkeypatch.setattr(world.pipe.db, "previews", lambda ids: ["x"] * len(ids))
    monkeypatch.setattr(measuring, "map_path", lambda path, _: path)

    def between(n, of):
        seen.append((n, of))
        if n == 2:
            raise measuring.GiveWay
    monkeypatch.setattr(world.pipe, "between", between, raising=False)
    with pytest.raises(measuring.GiveWay):
        measuring.measured(world.pipe, ids)
    assert seen == [(0, 3), (1, 3), (2, 3)] and c.execute("SELECT count(*) FROM almanac.quality").fetchone()[0] == 2
    world.pipe.between = None
    assert len(measuring.measured(world.pipe, ids)) == 3


def test_a_sort_steps_aside_for_a_run_and_says_how_far_it_is(world, admin, monkeypatch):  # noqa: F811
    step = watch.giving_way(world.pipe, False)
    assert step(0, 3, "somebody")
    world.pipe.between(400, 900)
    assert admin.home()["services"]["runner"]["sorting"] == {"n": 0, "of": 3, "photo": 400, "photos": 900}
    begun(world, admin, steps=["label"])
    assert not step(1, 3, "somebody else")
    monkeypatch.setattr(work, "stuck", lambda conn: True)
    assert step(1, 3, "somebody else")
    assert watch.SORT_TURN >= 300
    monkeypatch.setattr(watch, "SORT_TURN", 0)
    assert not step(1, 3, "somebody else"), "the run may be waiting for the runner"
    drawn = []
    monkeypatch.setattr(world.pipe, "mend", lambda: drawn.append(1) or 0)
    world.pipe.files.mended = -watch.MENDS * 2
    step(1, 3, "somebody else"), step(2, 3, "somebody else")
    assert drawn == [1], "sheets are looked after during a long sort too, but not at every step"
    work.alive(world.conn, "runner", {"writes": False})
    assert "sorting" not in admin.home()["services"]["runner"]


def test_only_the_years_nobody_sorted_are_guessed(world, admin):  # noqa: F811
    c, run = world.conn, {"since": date(2020, 1, 1), "until": None, "people": [world.a, world.b], "steps": list(work.STEPS)}
    watch.build(world.pipe, who=[world.a, world.b])
    whole = work.price(world.pipe, run)
    assert not whole["unsorted"] and not whole["guessed"] and whole["usd"]
    c.execute("UPDATE almanac.watched SET since='2021-01-01'")
    older = sum(world.pipe.db.count(u, date(2020, 1, 1), date(2021, 1, 1)) for u in (world.a, world.b))
    part = work.price(world.pipe, run)
    assert part["unsorted"] == older < part["images"] and abs(part["usd"] - part["guessed"] - whole["usd"]) < 1e-9


def test_only_the_sort_itself_gives_way(world, admin, monkeypatch):  # noqa: F811
    from almanac.quality import ask as measuring
    called = []

    def between(n, of):
        called.append(n)
        raise measuring.GiveWay
    monkeypatch.setattr(measuring, "_measure", lambda job: (job[0], {"sharp": 1.0}))
    monkeypatch.setattr(measuring, "map_path", lambda path, _: path)
    world.conn.execute("DELETE FROM almanac.quality")
    ids = [str(x) for x in world.pipe.library(world.a).rows["id"][:3]]
    monkeypatch.setattr(watch, "_sort", lambda pipe, *_: measuring.measured(pipe, ids))
    world.pipe.between = between
    assert watch.build(world.pipe) is None and called == [0] and world.pipe.between is None
    monkeypatch.setattr(world.pipe.db, "previews", lambda ids: ["x"] * len(ids))
    assert len(measuring.measured(world.pipe, ids)) == 3, "albums that follow afterwards are measured to the end"


def test_a_run_says_how_much_there_is_still_to_write(world, admin):  # noqa: F811
    begun(world, admin)
    run = lambda: work.opened(world.conn, "sending")[0]
    write = lambda: next(s for s in work.shown(world.pipe)[0]["steps"] if s["step"] == "write")
    while "label" not in run()["done"].get("laid", {}):
        work.tick(world.pipe, lambda *_: None)
        Queue(world.conn)
        world.conn.execute("UPDATE almanac.job SET state='done' WHERE kind='score'")
    a = write()["ahead"]
    assert a["n"] > 0 and a["of"] == a["n"] and a["usd"] > 0 and a["minutes"] is None and not write()["laid"], "before the first text is lined up"
    turn(world, All())
    done = work.shown(world.pipe)[0]
    assert done["state"] == "done" and next(s for s in done["steps"] if s["step"] == "write")["ahead"] is None


def test_what_is_still_to_write_follows_the_jobs_once_all_are_lined_up(world, admin):  # noqa: F811
    begun(world, admin)
    wid = work.opened(world.conn, "sending")[0]["id"]
    row = lambda laid: {"id": wid, "state": "sending", "done": {"texts": {"n": 40, "usd": 0.8, "done": 10}, "laid": {"write": {}} if laid else {}}}
    for i in range(20):
        world.conn.execute("INSERT INTO almanac.job (kind, key, payload, state, work_id) VALUES ('caption',%s,'{}','done',%s)", (f"x{i}", wid))
    a, b = work._ahead(world.conn, row(False), 5), work._ahead(world.conn, row(True), 5)
    assert (a["n"], a["of"]) == (30, 50) and abs(a["usd"] - 0.6) < 1e-9 and (b["n"], b["of"]) == (5, 25)


def test_a_trip_that_was_written_about_is_not_in_the_price_any_more(world, admin):  # noqa: F811
    first = begun(world, admin)
    assert any(r["key"].startswith("photo") for r in first["price"]["rows"])
    turn(world, All())
    left = lambda: {r["key"]: r["n"] for r in work.price(world.pipe, {"since": world.settings.date_floor, "until": None, "people": watch.people(world.pipe), "steps": list(work.STEPS)})["rows"]}
    assert not left(), "it may have had more key pictures, but none was worth a text"
    world.conn.execute("UPDATE almanac.answer SET created_at = now() + interval '1 minute'")
    assert not {k for k in left() if k.startswith(("score", "label", "occasion"))}, "new labels bring key pictures at the most"
