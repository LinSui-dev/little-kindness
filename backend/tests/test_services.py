"""Business regressions against isolated databases, including injected write failures."""
import sqlite3
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy.exc import IntegrityError

from backend.app import services as s


def count(db, table):
    with db.read() as c:
        return db.run(c, f'SELECT COUNT(*) FROM {table}').scalar_one()


def test_submission_retry_survives_pause_and_filter_changes(database, pool, request_factory):
    body, token = request_factory()
    original = s.submit(body, token)
    s.transition('pause')
    with database.write() as c:
        database.run(c, 'UPDATE activity_config SET min_length=100 WHERE id=1')
        database.run(c, 'INSERT INTO sensitive_words(word,enabled,created_at) VALUES(?,1,?)', ('小美好', database.now()))
    assert s.submit(body, token) == original
    assert count(database, 'participations') == 1
    assert count(database, 'blessings') == 3


def test_reused_request_with_changed_body_is_rejected(database, pool, request_factory):
    body, token = request_factory()
    s.submit(body, token)
    with pytest.raises(s.BusinessError) as exc:
        s.submit({**body, 'content': '愿你收获另一份温柔。'}, token)
    assert exc.value.code == 'REQUEST_CONFLICT'
    assert count(database, 'participations') == 1


@pytest.mark.parametrize('content', ['', '短', '好' * 201, '祝福带有\x00控制字符'])
def test_invalid_submission_leaves_no_partial_opportunity(database, pool, request_factory, content):
    body, token = request_factory(content)
    with pytest.raises(s.BusinessError):
        s.submit(body, token)
    assert count(database, 'participations') == 0
    assert count(database, 'blessings') == 2


def test_sensitive_nickname_is_rejected_atomically(database, pool, request_factory):
    with database.write() as c:
        database.run(c, 'INSERT INTO sensitive_words(word,enabled,created_at) VALUES(?,1,?)', ('禁用昵称', database.now()))
    body, token = request_factory(anonymous=False, author='禁用昵称')
    with pytest.raises(s.BusinessError) as exc:
        s.submit(body, token)
    assert exc.value.code == 'SENSITIVE_CONTENT'
    assert count(database, 'participations') == 0


def test_draw_excludes_own_submission_and_is_idempotent(database, pool, request_factory):
    body, token = request_factory()
    created = s.submit(body, token)
    drawn = s.draw(token)
    assert drawn['participationId'] == created['participationId']
    assert drawn['result']['content'] != body['content']
    assert s.draw(token) == drawn
    assert count(database, 'draw_records') == 1
    with database.read() as c:
        assert database.stock(c)['reserve'] == 2


def test_result_snapshot_ignores_later_activity_configuration(database, pool, request_factory):
    body, token = request_factory()
    s.submit(body, token)
    original = s.draw(token)
    with database.write() as c:
        database.run(c, "UPDATE activity_config SET activity_name='新的活动名称',card_footer='新的卡片文案' WHERE id=1")
    assert s.draw(token) == original


@pytest.mark.parametrize('transition', ['pause', 'end'])
def test_existing_opportunity_can_draw_after_submissions_close(database, pool, request_factory, transition):
    body, token = request_factory()
    s.submit(body, token)
    s.transition(transition)
    other, other_token = request_factory()
    with pytest.raises(s.BusinessError):
        s.submit(other, other_token)
    assert s.draw(token)['status'] == 'COMPLETED'


def test_inventory_protection_rejects_whole_batch(database, pool, request_factory):
    body, token = request_factory()
    s.submit(body, token)
    with pytest.raises(s.BusinessError) as exc:
        s.delete_blessings(pool)
    assert exc.value.code == 'STOCK_INSUFFICIENT'
    with database.read() as c:
        assert database.stock(c)['available'] == 3
        assert database.stock(c)['reserve'] == 2


def test_draw_transaction_failure_rolls_back_consumption(database, pool, request_factory):
    body, token = request_factory()
    s.submit(body, token)
    with database.write() as c:
        database.run(c, "CREATE TRIGGER reject_result BEFORE INSERT ON draw_records BEGIN SELECT RAISE(ABORT,'injected result failure'); END")
    with pytest.raises(IntegrityError):
        s.draw(token)
    with database.read() as c:
        assert database.stock(c)['available'] == 3
        assert s.participation(c, token)['status'] == 'PENDING'
    assert count(database, 'draw_records') == 0


def test_import_skips_invalid_rows_and_commit_is_idempotent(database):
    preview = s.create_preview([
        {'row': 1, 'content': '愿你总能找到生活中的小小美好。', 'rarity': 'NORMAL', 'author': ''},
        {'row': 2, 'content': '短', 'rarity': 'NORMAL', 'author': ''},
        {'row': 3, 'content': '愿你总能找到生活中的小小美好。', 'rarity': 'HIDDEN', 'author': ''},
    ], 'TEXT')
    assert (preview['valid'], preview['invalid']) == (2, 1)
    assert preview['items'][2]['duplicate']
    first = s.commit_import(preview['batchId'])
    second = s.commit_import(preview['batchId'])
    assert first['imported'] == second['imported'] == 2
    assert second['alreadyCommitted']
    assert count(database, 'blessings') == 2


def test_forced_reset_preserves_configuration_and_pending_backup(database, pool, request_factory):
    body, token = request_factory()
    s.submit(body, token)
    s.transition('end')
    with database.read() as c:
        cfg = database.config(c)
    with pytest.raises(s.BusinessError):
        s.reset(cfg['activity_id'], cfg['activity_name'], False, False)
    reset = s.reset(cfg['activity_id'], cfg['activity_name'], True, True)
    assert reset['expiredOpportunities'] == 1
    assert reset['activityId'] != cfg['activity_id']
    assert count(database, 'participations') == 0
    with database.read() as c:
        after = database.config(c)
        assert after['activity_name'] == cfg['activity_name']
        assert after['status'] == 'NOT_STARTED'
    with closing(sqlite3.connect(database.DATA / 'backups' / reset['backup'])) as backup:
        assert backup.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert backup.execute("SELECT COUNT(*) FROM participations WHERE status='PENDING'").fetchone()[0] == 1


def test_backup_failure_prevents_reset(database, pool, monkeypatch):
    s.transition('end')
    with database.read() as c:
        cfg = database.config(c)
    def unavailable(*args, **kwargs):
        raise OSError('Simulated disk failure')
    monkeypatch.setattr(s, 'backup', unavailable)
    with pytest.raises(OSError):
        s.reset(cfg['activity_id'], cfg['activity_name'], False, False)
    assert count(database, 'blessings') == 2
    with database.read() as c:
        assert database.config(c)['activity_id'] == cfg['activity_id']


def test_parallel_repeated_draws_return_one_result(database, pool, request_factory):
    body, token = request_factory()
    s.submit(body, token)
    barrier = Barrier(8)
    def attempt(_):
        barrier.wait(timeout=10)
        return s.draw(token)
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(attempt, range(8)))
    assert all(result == results[0] for result in results)
    assert count(database, 'draw_records') == 1
