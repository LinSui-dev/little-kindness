"""Business rules shared by the public and local administrator applications."""
from __future__ import annotations

import hashlib
import io
import json
import unicodedata
import zipfile
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from openpyxl import Workbook, load_workbook

from .database import backup, config, read, log, many, now, one, run, stock, write


class BusinessError(Exception):
    def __init__(self, code, message, status=409):
        self.code, self.message, self.status = code, message, status


def fail(code, message, status=409):
    raise BusinessError(code, message, status)


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def normalized(value):
    value = unicodedata.normalize('NFKC', value).strip()
    if any(unicodedata.category(ch) in ('Cc', 'Cs', 'Cf') and ch not in '\n\t' for ch in value):
        fail('INVALID_CONTENT', '请移除不可见字符或特殊控制字符。', 422)
    return value


def validate_blessing(c, content, author, rarity='NORMAL', validation_context=None):
    if validation_context is None:
        cfg = config(c)
        words = many(c, 'SELECT word FROM sensitive_words WHERE enabled=1')
    else:
        cfg, words = validation_context
    content, author = normalized(content), normalized(author or '') or '匿名赠送者'
    if not cfg['min_length'] <= len(content) <= cfg['max_length']:
        fail('INVALID_CONTENT', f"祝福需要 {cfg['min_length']}–{cfg['max_length']} 个字。", 422)
    if author != '匿名赠送者' and len(author) > cfg['max_author_length']:
        fail('INVALID_AUTHOR', f"昵称不能超过 {cfg['max_author_length']} 个字。", 422)
    if rarity not in ('NORMAL', 'HIDDEN'):
        fail('INVALID_CONTENT', '祝福类型应为 NORMAL 或 HIDDEN。', 422)
    merged = (content + '\n' + author).casefold()
    if any(w['word'].casefold() in merged for w in words):
        fail('SENSITIVE_CONTENT', '内容或昵称包含暂不适合展示的文字，请修改后提交。', 422)
    return content, author, rarity


def insert_blessing(c, content, author, rarity, source, batch=None):
    stamp = now()
    result = run(c, '''INSERT INTO blessings
        (content,author,rarity,source,status,import_batch_id,created_at,updated_at)
        VALUES(?,?,?,?,'AVAILABLE',?,?,?)''', (content, author, rarity, source, batch, stamp, stamp))
    return result.lastrowid


def participation_result(c, p):
    data = {'participationId': p['id'], 'status': p['status']}
    if p['status'] == 'COMPLETED':
        r = one(c, 'SELECT * FROM draw_records WHERE participation_id=?', (p['id'],))
        if not r:
            raise RuntimeError('Completed participation is missing its result')
        data['result'] = dict(content=r['content_snapshot'], author=r['author_snapshot'],
            rarity=r['rarity_snapshot'], activityName=r['activity_name_snapshot'],
            cardFooter=r['card_footer_snapshot'], drawnAt=r['created_at'])
    return data


def participation(c, token):
    p = one(c, 'SELECT * FROM participations WHERE token_hash=?', (digest(token),))
    if not p:
        fail('NOT_FOUND', '没有找到该凭证对应的参与记录。', 404)
    return p


def submit(payload, token):
    # Hash original validated request before mutable content/config validation.
    request_hash = digest(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
    token_hash = digest(token)
    with write() as c:
        old = one(c, 'SELECT * FROM participations WHERE request_id=? OR token_hash=?',
                  (payload['requestId'], token_hash))
        if old:
            if (old['request_id'], old['token_hash'], old['request_hash']) != (payload['requestId'], token_hash, request_hash):
                fail('REQUEST_CONFLICT', '请求与原始提交不一致，请恢复原来的参与记录。')
            return participation_result(c, old)
        cfg = config(c)
        if payload['activityId'] != cfg['activity_id']:
            fail('ACTIVITY_CHANGED', '活动已更新，请重新进入页面。')
        if cfg['status'] != 'RUNNING':
            code = {'NOT_STARTED': 'ACTIVITY_NOT_STARTED', 'PAUSED': 'ACTIVITY_PAUSED', 'ENDED': 'ACTIVITY_ENDED'}[cfg['status']]
            fail(code, '当前活动暂不接受新的祝福。')
        if stock(c)['reserve'] < 1:
            fail('STOCK_INSUFFICIENT', '正在补充祝福，请稍后再来。')
        content, author, _ = validate_blessing(c, payload['content'], '' if payload['anonymous'] else payload.get('author', ''))
        bid = insert_blessing(c, content, author, 'NORMAL', 'USER')
        pid = str(uuid4())
        run(c, '''INSERT INTO participations
            (id,submitted_blessing_id,token_hash,request_id,request_hash,status,created_at)
            VALUES(?,?,?,?,?,'PENDING',?)''', (pid, bid, token_hash, payload['requestId'], request_hash, now()))
        return {'participationId': pid, 'status': 'PENDING'}


def draw(token):
    with write() as c:
        p = participation(c, token)
        if p['status'] == 'COMPLETED':
            return participation_result(c, p)
        b = one(c, "SELECT * FROM blessings WHERE status='AVAILABLE' AND id!=? ORDER BY RANDOM() LIMIT 1",
                (p['submitted_blessing_id'],))
        if b is None:
            fail('STOCK_INSUFFICIENT', '祝福正在补充，你的机会会为你保留。')
        stamp, cfg = now(), config(c)
        result = run(c, "UPDATE blessings SET status='DRAWN',drawn_at=?,updated_at=? WHERE id=? AND status='AVAILABLE'",
                     (stamp, stamp, b['id']))
        if result.rowcount != 1:
            fail('SERVER_BUSY', '服务器繁忙，请使用原机会重试。', 503)
        run(c, '''INSERT INTO draw_records(participation_id,blessing_id,content_snapshot,author_snapshot,
            rarity_snapshot,activity_name_snapshot,card_footer_snapshot,created_at) VALUES(?,?,?,?,?,?,?,?)''',
            (p['id'], b['id'], b['content'], b['author'], b['rarity'], cfg['activity_name'], cfg['card_footer'], stamp))
        run(c, "UPDATE participations SET status='COMPLETED',completed_at=? WHERE id=?", (stamp, p['id']))
        p['status'] = 'COMPLETED'
        return participation_result(c, p)


def dashboard(c):
    stats = stock(c)
    stats['participations'] = run(c, 'SELECT COUNT(*) FROM participations').scalar_one()
    stats['completed'] = stats['participations'] - stats['pending']
    stats['normal'] = run(c, "SELECT COUNT(*) FROM blessings WHERE status='AVAILABLE' AND rarity='NORMAL'").scalar_one()
    stats['hidden'] = stats['available'] - stats['normal']
    stats['hiddenDrawn'] = run(c, "SELECT COUNT(*) FROM draw_records WHERE rarity_snapshot='HIDDEN'").scalar_one()
    stats['contributions'] = run(c, "SELECT COUNT(*) FROM blessings WHERE source='USER'").scalar_one()
    cfg = config(c)
    stats['warning'] = stats['reserve'] < cfg['warning_stock']
    stats['status'] = cfg['status']
    stats['startedAt'] = cfg['started_at']
    end = datetime.fromisoformat(cfg['ended_at']) if cfg['ended_at'] else datetime.now(timezone.utc)
    stats['runtimeSeconds'] = max(0, int((end - datetime.fromisoformat(cfg['started_at'])).total_seconds())) if cfg['started_at'] else 0
    return stats


def delete_blessings(ids):
    ids = list(dict.fromkeys(ids))
    if not ids or len(ids) > 5000:
        fail('INVALID_CONTENT', '请选择 1–5000 条祝福。', 422)
    marks = ','.join('?' for _ in ids)
    with write() as c:
        rows = many(c, f'SELECT * FROM blessings WHERE id IN ({marks})', tuple(ids))
        if len(rows) != len(ids) or any(r['status'] != 'AVAILABLE' for r in rows):
            fail('REQUEST_CONFLICT', '只能移除仍在奖池中的祝福，请刷新列表。')
        if stock(c)['reserve'] - len(rows) < 1:
            fail('STOCK_INSUFFICIENT', '移除后必须至少保留 1 条安全余量，以保障已有机会。')
        run(c, f"UPDATE blessings SET status='REMOVED',removed_at=?,updated_at=? WHERE id IN ({marks})", (now(), now(), *ids))
        log(c, 'BLESSINGS_REMOVE', detail=json.dumps(ids))


def transition(action):
    transitions = {'start': ('NOT_STARTED', 'RUNNING'), 'pause': ('RUNNING', 'PAUSED'),
                   'resume': ('PAUSED', 'RUNNING'), 'end': (('RUNNING', 'PAUSED'), 'ENDED')}
    if action not in transitions:
        fail('NOT_FOUND', '没有找到该操作。', 404)
    with write() as c:
        cfg = config(c)
        before, after = transitions[action]
        if cfg['status'] not in ((before,) if isinstance(before, str) else before):
            fail('REQUEST_CONFLICT', '活动状态已改变，请刷新后操作。')
        s = stock(c)
        if action in ('start', 'resume') and (s['reserve'] < 1 or (action == 'start' and s['available'] < cfg['min_start_stock'])):
            fail('STOCK_INSUFFICIENT', '库存不足，请补充奖池后再开始。')
        # No writes happen before backup: a separate SQLite read connection can safely snapshot.
        if action in ('start', 'end'):
            backup(action)
        run(c, 'UPDATE activity_config SET status=?,updated_at=? WHERE id=1', (after, now()))
        if action == 'start':
            run(c, 'UPDATE activity_config SET started_at=? WHERE id=1', (now(),))
        if action == 'end':
            run(c, 'UPDATE activity_config SET ended_at=? WHERE id=1', (now(),))
        log(c, 'ACTIVITY_' + action.upper(), cfg['activity_id'])
        result = config(c)
    if action == 'end':
        try:
            # The end state has committed; take an additional snapshot of the ended activity.
            with write():
                backup('ended')
        except Exception:
            result['backupWarning'] = '活动已结束，但结束后备份失败；结束前备份已保留，请立即手动备份并检查磁盘。'
    return result


def reset(activity_id, confirm_name, force, acknowledge):
    with write() as c:
        cfg = config(c)
        if activity_id != cfg['activity_id'] or confirm_name != cfg['activity_name'] or cfg['status'] != 'ENDED':
            fail('REQUEST_CONFLICT', '需结束活动并正确输入当前活动名称后才能重置。')
        pending = stock(c)['pending']
        if pending and not (force and acknowledge):
            fail('REQUEST_CONFLICT', f'仍有 {pending} 个未兑现机会；强制重置必须明确确认这些机会将失效。')
        saved = backup('before-reset')
        for table in ('draw_records', 'participations', 'blessings', 'import_batches', 'operation_logs'):
            run(c, f'DELETE FROM {table}')
        new_id = str(uuid4())
        run(c, "UPDATE activity_config SET activity_id=?,status='NOT_STARTED',started_at=NULL,ended_at=NULL,updated_at=? WHERE id=1",
            (new_id, now()))
        log(c, 'ACTIVITY_RESET', new_id, json.dumps({'backup': saved.name, 'expiredOpportunities': pending, 'previousActivityId': activity_id}))
        return {'activityId': new_id, 'backup': saved.name, 'expiredOpportunities': pending}


def preview_import(c, rows):
    if not rows or len(rows) > 5000:
        fail('INVALID_CONTENT', '每批需要 1–5000 条数据。', 422)
    existing = {r['content'] for r in many(c, 'SELECT content FROM blessings')}
    validation_context = (config(c), many(c, 'SELECT word FROM sensitive_words WHERE enabled=1'))
    seen, preview = set(), []
    for r in rows:
        raw = str(r.get('content') or '')
        try:
            content, author, rarity = validate_blessing(c, raw, str(r.get('author') or ''), str(r.get('rarity') or 'NORMAL'), validation_context)
            duplicate = content in existing or content in seen
            seen.add(content)
            preview.append(dict(row=r['row'], content=content, author=author, rarity=rarity, valid=True, duplicate=duplicate, error=''))
        except BusinessError as exc:
            preview.append(dict(row=r['row'], content=raw, author=str(r.get('author') or ''), rarity=str(r.get('rarity') or ''), valid=False, duplicate=False, error=exc.message))
    return preview


def create_preview(rows, kind, filename=''):
    # Preview validation is read-only; hold the write lock only to save its batch.
    with read() as c:
        preview = preview_import(c, rows)
    with write() as c:
        # Bound retained preview data; committed batches remain for audit/idempotency.
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
        run(c, "DELETE FROM import_batches WHERE status='PREVIEW' AND created_at<?", (cutoff,))
        bid, valid = str(uuid4()), sum(r['valid'] for r in preview)
        run(c, '''INSERT INTO import_batches(id,import_type,filename,total_count,success_count,failed_count,payload,status,created_at)
            VALUES(?,?,?,?,?,?,?,'PREVIEW',?)''', (bid, kind, filename, len(rows), valid, len(rows) - valid, json.dumps(rows, ensure_ascii=False), now()))
        return {'batchId': bid, 'items': preview, 'total': len(rows), 'valid': valid, 'invalid': len(rows) - valid,
                'expiresInSeconds': 1800}


def commit_import(bid):
    with write() as c:
        batch = one(c, 'SELECT * FROM import_batches WHERE id=?', (bid,))
        if not batch:
            fail('NOT_FOUND', '导入预览不存在或已过期。', 404)
        if batch['status'] == 'COMMITTED':
            return {'batchId': bid, 'imported': batch['success_count'], 'invalid': batch['failed_count'], 'alreadyCommitted': True}
        if datetime.now(timezone.utc) - datetime.fromisoformat(batch['created_at']) > timedelta(minutes=30):
            fail('REQUEST_CONFLICT', '预览已过期，请重新预览。')
        rows = preview_import(c, json.loads(batch['payload']))
        valid = [r for r in rows if r['valid']]
        if not valid:
            fail('INVALID_CONTENT', '没有可导入的有效行。', 422)
        for r in valid:
            insert_blessing(c, r['content'], r['author'], r['rarity'], 'IMPORT', bid)
        run(c, "UPDATE import_batches SET status='COMMITTED',success_count=?,failed_count=?,payload='[]' WHERE id=?",
            (len(valid), len(rows) - len(valid), bid))
        log(c, 'IMPORT_COMMIT', bid, f'imported={len(valid)}; invalid={len(rows)-len(valid)}')
        return {'batchId': bid, 'imported': len(valid), 'invalid': len(rows) - len(valid),
                'errors': [r for r in rows if not r['valid']]}


def excel_rows(raw):
    if len(raw) > 5 * 1024 * 1024:
        fail('INVALID_CONTENT', 'Excel 文件不能超过 5MB。', 422)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > 30 * 1024 * 1024 or len(z.infolist()) > 1000:
                fail('INVALID_CONTENT', '文件解压后过大，请使用提供的模板。', 422)
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
        try:
            sheet = wb.active
            iterator = sheet.iter_rows(values_only=True)
            header = next(iterator, ())
            names = [str(v or '').strip() for v in header]
            if '祝福内容' not in names:
                fail('INVALID_CONTENT', '表头中需要“祝福内容”列，请使用导入模板。', 422)
            result = []
            for n, cells in enumerate(iterator, 2):
                if n > 10001:
                    fail('INVALID_CONTENT', '工作表行数过多，请删除多余空行。', 422)
                if not any(v is not None and str(v).strip() for v in cells):
                    continue
                data = dict(zip(names, cells))
                rarity = str(data.get('祝福类型') or 'NORMAL').strip()
                rarity = {'普通': 'NORMAL', '普通款': 'NORMAL', '隐藏': 'HIDDEN', '隐藏款': 'HIDDEN'}.get(rarity, rarity.upper())
                result.append(dict(row=n, content=str(data.get('祝福内容') or ''), author=str(data.get('赠送者') or ''), rarity=rarity))
                if len(result) > 5000:
                    fail('INVALID_CONTENT', '每批最多导入 5000 条。', 422)
            return result
        finally:
            wb.close()
    except BusinessError:
        raise
    except Exception:
        fail('INVALID_CONTENT', '无法读取此文件，请上传有效的 .xlsx 文件。', 422)


def workbook_bytes(headers, rows):
    from openpyxl.styles import Alignment, Font
    wb = Workbook()
    ws = wb.active
    ws.title = '祝福数据'
    for row in [headers, *rows]:
        safe = []
        for value in row:
            if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
                value = "'" + value
            safe.append(value)
        ws.append(safe)
    for row in ws:
        for cell in row:
            cell.font = Font(name='宋体', size=11)
            cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 26 if col[0].column_letter != 'B' else 48
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()
