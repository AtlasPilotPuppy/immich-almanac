import uuid
from datetime import date

import pytest

from almanac import store
from almanac.config import ConsentMode, Settings
from almanac.jobs import Queue
from almanac.ledger import BudgetExceeded, Change, Ledger
from almanac.models import ConsentDenied, Gateway, InvalidModelOutput, ModelSpec, Reply, Request
from almanac.publish import DryRunPublisher
from almanac.source.db import ImmichDB, UnsupportedImmichVersion


def test_migrations_apply_once_and_roll_back(conn):
    assert store.migrate(conn) == []
    assert store.rollback(conn) == "0060_rerun" and store.rollback(conn) == "0059_replaced_link" and store.rollback(conn) == "0058_passed_over" and store.rollback(conn) == "0057_guests_wait" and store.rollback(conn) == "0056_settled" and store.rollback(conn) == "0055_quicker" and store.rollback(conn) == "0054_heard" and store.rollback(conn) == "0053_credits" and store.rollback(conn) == "0052_under_way" and store.rollback(conn) == "0051_known_there" and store.rollback(conn) == "0050_weight_said" and store.rollback(conn) == "0049_tagged" and store.rollback(conn) == "0048_named_by_others" and store.rollback(conn) == "0047_ask_first" and store.rollback(conn) == "0046_same_face" and store.rollback(conn) == "0045_kept_faces" and store.rollback(conn) == "0044_added_later" and store.rollback(conn) == "0043_who_gets_it" and store.rollback(conn) == "0042_whose_links" and store.rollback(conn) == "0041_day_name" and store.rollback(conn) == "0040_words_albums" and store.rollback(conn) == "0039_people" and store.rollback(conn) == "0038_lent_seen" and store.rollback(conn) == "0037_lent" and store.rollback(conn) == "0036_photo_facts" and store.rollback(conn) == "0035_album_owner" and store.rollback(conn) == "0034_immich_keys" and store.rollback(conn) == "0033_album_size" and store.rollback(conn) == "0032_results_of_a_run" and store.rollback(conn) == "0031_trip_pictures" and store.rollback(conn) == "0030_access" and store.rollback(conn) == "0029_work" and store.rollback(conn) == "0028_keys" and store.rollback(conn) == "0027_batches" and store.rollback(conn) == "0026_instance" and store.rollback(conn) == "0025_score_stopped" and store.rollback(conn) == "0024_photo_score" and store.rollback(conn) == "0023_picks" and store.rollback(conn) == "0022_quality_shown" and store.rollback(conn) == "0021_quality_go_ahead" and store.rollback(conn) == "0020_quality_draft" and store.rollback(conn) == "0019_photo_mark" and store.rollback(conn) == "0018_graph" and store.rollback(conn) == "0017_stacks_first" and store.rollback(conn) == "0016_prints" and store.rollback(conn) == "0015_quality" and store.rollback(conn) == "0014_typed_by" and store.rollback(conn) == "0013_keys_and_judge" and store.rollback(conn) == "0012_text_told" and store.rollback(conn) == "0011_voices" and store.rollback(conn) == "0010_caption_basis" and store.rollback(conn) == "0009_caption_sheets" and store.rollback(conn) == "0008_captions" and store.rollback(conn) == "0007_chapters" and store.rollback(conn) == "0006_typed_words" and store.rollback(conn) == "0005_answer_photos" and store.rollback(conn) == "0004_go_ahead" and store.rollback(conn) == "0003_held_back" and store.rollback(conn) == "0002_pipeline" and store.rollback(conn) == "0001_init"
    assert conn.execute("select to_regclass('almanac.job')").fetchone()[0] is None
    assert store.migrate(conn) == ["0001_init", "0002_pipeline", "0003_held_back", "0004_go_ahead", "0005_answer_photos", "0006_typed_words", "0007_chapters", "0008_captions", "0009_caption_sheets", "0010_caption_basis", "0011_voices", "0012_text_told", "0013_keys_and_judge", "0014_typed_by", "0015_quality", "0016_prints", "0017_stacks_first", "0018_graph", "0019_photo_mark", "0020_quality_draft", "0021_quality_go_ahead", "0022_quality_shown", "0023_picks", "0024_photo_score", "0025_score_stopped", "0026_instance", "0027_batches", "0028_keys", "0029_work", "0030_access", "0031_trip_pictures", "0032_results_of_a_run", "0033_album_size", "0034_immich_keys", "0035_album_owner", "0036_photo_facts", "0037_lent", "0038_lent_seen", "0039_people", "0040_words_albums", "0041_day_name", "0042_whose_links", "0043_who_gets_it", "0044_added_later", "0045_kept_faces", "0046_same_face", "0047_ask_first", "0048_named_by_others", "0049_tagged", "0050_weight_said", "0051_known_there", "0052_under_way", "0053_credits", "0054_heard", "0055_quicker", "0056_settled", "0057_guests_wait", "0058_passed_over", "0059_replaced_link", "0060_rerun"]


def test_source_reads_in_pages_and_is_read_only(dsn, conn, make):
    owner = make.user()
    ids = [make.asset(owner) for _ in range(5)]
    make.asset(owner, visibility="hidden")
    src = ImmichDB(dsn)
    assert src.require_supported_version() == "4.0.0"
    assert [a.id for a in src.assets(owner, date(2022, 1, 1), page=2)] == ids
    with pytest.raises(Exception, match="read-only"):
        src.conn.execute("DELETE FROM public.asset")
    conn.execute("INSERT INTO public.version_history (version) VALUES ('9.9.9')")
    with pytest.raises(UnsupportedImmichVersion):
        src.require_supported_version()


def test_queue_is_idempotent_and_reclaims_dead_workers(conn):
    q = Queue(conn)
    assert q.enqueue("k", "a") is True and q.enqueue("k", "a") is False
    first = q.claim("k", lease_seconds=0)          # worker dies holding it
    second = q.claim("k")
    assert second.id == first.id and second.attempts == 2
    assert q.complete(first) is False              # the stale worker is fenced off
    assert q.complete(second) is True and q.claim("k") is None


def test_queue_gives_up_after_max_attempts(conn):
    q = Queue(conn)
    q.enqueue("k", "poison")
    for _ in range(5):
        assert q.claim("k", lease_seconds=0)
    assert q.claim("k") is None and q.bury() == 1
    assert conn.execute("select state from almanac.job").fetchone()[0] == "dead"


def _snapshot(conn):
    return conn.execute('select a.id, a."updateId", e."updateId" from public.asset a '
                        'join public.asset_exif e on e."assetId"=a.id order by 1').fetchall()


def test_dry_run_protects_user_curation_and_writes_nothing(dsn, conn, make):
    me, other = make.user(), make.user()
    a, b, c = make.asset(me), make.asset(me), make.asset(me, rating=2)
    theirs = make.asset(other)
    before = _snapshot(conn)
    ledger = Ledger(conn)
    run = ledger.start_run("test", dry_run=True)
    stack = lambda *i: Change("create_stack", me, {"asset_ids": [str(x) for x in i]})
    rate = lambda i: Change("set_rating", me, {"asset_id": str(i)}, after={"rating": 4})
    result = DryRunPublisher(ImmichDB(dsn), ledger).publish(run, [
        stack(a, b), stack(b, c), stack(a, theirs), rate(a), rate(c), rate(theirs), rate(uuid.uuid4())])
    assert [x.op for x in result.accepted] == ["create_stack", "set_rating"]
    assert [reason for _, reason in result.rejected] == [
        "already stacked in this run", "asset belongs to another user", "already rated",
        "asset belongs to another user", "asset missing or deleted"]
    assert _snapshot(conn) == before
    assert conn.execute("select count(*) from public.stack").fetchone()[0] == 0


def test_archive_never_hides_favourites_or_stacks(dsn, conn, make):
    me = make.user()
    plain, fav, good, a, b = (make.asset(me), make.asset(me), make.asset(me, rating=4),
                              make.asset(me), make.asset(me))
    conn.execute('UPDATE public.asset SET "isFavorite"=true WHERE id=%s', (fav,))
    ledger = Ledger(conn)
    archive = lambda i: Change("set_visibility", me, {"asset_id": str(i)}, after={"visibility": "archive"})
    result = DryRunPublisher(ImmichDB(dsn), ledger).publish(ledger.start_run("t", True), [
        Change("create_stack", me, {"asset_ids": [str(a), str(b)]}),
        archive(plain), archive(fav), archive(good), archive(a)])
    assert [c.op for c in result.accepted] == ["create_stack", "set_visibility"]
    assert result.accepted[1].target["asset_id"] == str(plain)
    assert [r for _, r in result.rejected] == [
        "the user or Almanac values this photo"] * 2 + ["stacked"]


def test_cross_user_and_malformed_changes_are_refused(dsn, conn, make):
    me, other = make.user(), make.user()
    mine, mine2, theirs = make.asset(me), make.asset(me, rating=5), make.asset(other)
    hidden = make.asset(me, visibility="locked")
    their_album = uuid.uuid4()
    conn.execute('INSERT INTO public.album (id, "albumName", description) VALUES (%s,\'x\',\'\')', (their_album,))
    conn.execute('INSERT INTO public.album_user ("albumId","userId",role) VALUES (%s,%s,\'owner\')',
                 (their_album, other))
    album = lambda *i: Change("create_album", me, {"asset_ids": [str(x) for x in i]})
    changes = [
        album(mine, theirs),
        album(hidden),
        Change("add_album_assets", me, {"album_id": str(their_album), "asset_ids": [str(mine)]}),
        Change("create_memory", me, {"asset_ids": [str(theirs)]}),
        Change("set_rating", me, {"asset_ids": [str(mine), str(mine2)]}, after={"rating": 1}),
        Change("delete_album", me, {"asset_ids": [str(mine)]}),
    ]
    ledger = Ledger(conn)
    publisher = DryRunPublisher(ImmichDB(dsn), ledger)
    result = publisher.publish(ledger.start_run("t", True), changes)
    assert result.accepted == []
    assert [r for _, r in result.rejected] == [
        "asset belongs to another user", "hidden or locked asset", "not the owner's album",
        "asset belongs to another user", "needs exactly one asset_id", "unsupported operation"]
    one_sided = DryRunPublisher(ImmichDB(dsn), ledger, frozenset({me}))
    assert not one_sided.publish(ledger.start_run("t", True), [album(mine, theirs)]).accepted
    both = DryRunPublisher(ImmichDB(dsn), ledger, frozenset({me, other}))
    assert both.publish(ledger.start_run("t", True), [album(mine, theirs)]).accepted


def test_refusal_holds_when_ids_arrive_as_strings(conn):
    owner, provider = uuid.uuid4(), FakeProvider()
    _consent(conn, owner, False)
    gw = Gateway(Settings(budget_usd=1.0, consent_mode=ConsentMode.OPT_OUT), conn, {"fireworks": provider})
    with pytest.raises(ConsentDenied):
        gw.run(MODEL, REQ, [str(owner)])
    assert provider.calls == 0


def test_undo_plan_reverses_applied_changes_newest_first(conn):
    ledger, me = Ledger(conn), uuid.uuid4()
    run = ledger.start_run("test", dry_run=False)
    ledger.record(run, Change("create_album", me, {"album_id": "x"}), status="applied")
    ledger.record(run, Change("set_rating", me, {"asset_id": "y"}, {"rating": None}, {"rating": 4}), "applied")
    ledger.record(run, Change("create_stack", me, {"asset_ids": []}))  # only planned: not undone
    plan = ledger.undo_plan(run)
    assert [c.op for c in plan] == ["set_rating", "delete_album"]
    assert plan[0].after == {"rating": None}


class FakeProvider:
    def __init__(self, text='{"ok": true}'):
        self.text, self.calls = text, 0

    def complete(self, model, request):
        self.calls += 1
        return Reply(self.text, 1000, 100)


MODEL = ModelSpec("m", 1.0, 1.0, 1000)
REQ = Request("t1", "p", {"type": "object", "required": ["ok"]}, images=(b"img",))


def _gateway(conn, provider, budget=1.0):
    return Gateway(Settings(budget_usd=budget), conn, {"fireworks": provider})


def _consent(conn, owner, value):
    conn.execute("insert into almanac.user_setting (owner_id, cloud_consent) values (%s,%s) on conflict (owner_id) "
                 "do update set cloud_consent=excluded.cloud_consent", (owner, value))


def test_gateway_consent_cache_and_withdrawal(conn):
    owner, provider = uuid.uuid4(), FakeProvider()
    gw = _gateway(conn, provider)
    with pytest.raises(ConsentDenied):
        gw.run(MODEL, REQ, [owner])
    with pytest.raises(ConsentDenied):
        gw.run(MODEL, REQ, [])
    _consent(conn, owner, True)
    assert gw.run(MODEL, REQ, [owner]) == gw.run(MODEL, REQ, [owner]) == {"ok": True}
    assert provider.calls == 1
    _consent(conn, owner, False)
    with pytest.raises(ConsentDenied):
        gw.run(MODEL, REQ, [owner])
    with pytest.raises(ConsentDenied):  # one refusal blocks a shared contact sheet
        other = uuid.uuid4()
        _consent(conn, other, True)
        gw.run(MODEL, REQ, [other, owner])


def test_gateway_budget_and_bad_output(conn):
    owner = uuid.uuid4()
    _consent(conn, owner, True)
    provider = FakeProvider()
    with pytest.raises(BudgetExceeded):
        _gateway(conn, provider, budget=0.0001).run(MODEL, REQ, [owner])
    assert provider.calls == 0
    with pytest.raises(InvalidModelOutput):
        _gateway(conn, FakeProvider("nonsense")).run(MODEL, REQ, [owner])
    assert Ledger(conn).spent() == pytest.approx(0.0011)  # billed even though unusable


def test_programs_wait_for_the_tables_they_need(conn, dsn, tmp_path, capsys):
    import threading

    (tmp_path / "9998_there.up.sql").write_text("SELECT 1")
    conn.execute("INSERT INTO almanac.schema_migration (name) VALUES ('9998_there')")
    try:
        store.ready(dsn, tmp_path)
        assert capsys.readouterr().out == ""
        (tmp_path / "9999_new.up.sql").write_text("SELECT 1")
        waiting = threading.Thread(target=store.ready, args=(dsn, tmp_path, 0.05), daemon=True)
        waiting.start()
        waiting.join(0.4)
        assert waiting.is_alive()
        conn.execute("INSERT INTO almanac.schema_migration (name) VALUES ('9999_new')")
        waiting.join(5)
        assert not waiting.is_alive() and "waiting for 1 change" in capsys.readouterr().out
    finally:
        conn.execute("DELETE FROM almanac.schema_migration WHERE name LIKE '999%'")
