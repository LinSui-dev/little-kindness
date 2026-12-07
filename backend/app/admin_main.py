from __future__ import annotations

import io
import re
import secrets
from urllib.parse import quote, urlsplit
from typing import Literal

import qrcode
from fastapi import File, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from . import services as s
from .database import backup, config, read, log, many, now, one, run, stock, write
from .web import create_app, mount_frontend, ok

app = create_app(admin=True)
P = '/api/v1/admin'


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Blessing(StrictModel):
    content: str = Field(max_length=4000)
    author: str = Field(default='', max_length=200)
    rarity: Literal['NORMAL', 'HIDDEN'] = 'NORMAL'


class BlessingPatch(StrictModel):
    content: str | None = Field(default=None, max_length=4000)
    author: str | None = Field(default=None, max_length=200)
    rarity: Literal['NORMAL', 'HIDDEN'] | None = None


class Ids(StrictModel):
    ids: list[int] = Field(min_length=1, max_length=5000)


class TextImport(StrictModel):
    text: str = Field(max_length=2000000)
    rarity: Literal['NORMAL', 'HIDDEN'] = 'NORMAL'
    author: str = Field(default='', max_length=200)


class Batch(StrictModel):
    batchId: str = Field(max_length=64)


class Word(StrictModel):
    word: str = Field(min_length=1, max_length=100)


class Reset(StrictModel):
    activityId: str
    confirmName: str
    force: bool = False
    acknowledgeLostOpportunities: bool = False


class ConfigPatch(StrictModel):
    activity_name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    organizer: str | None = Field(default=None, max_length=100)
    card_footer: str | None = Field(default=None, max_length=300)
    public_url: str | None = Field(default=None, max_length=1000)
    min_length: int | None = Field(default=None, ge=1, le=2000)
    max_length: int | None = Field(default=None, ge=1, le=2000)
    max_author_length: int | None = Field(default=None, ge=1, le=100)
    min_start_stock: int | None = Field(default=None, ge=1, le=100000)
    warning_stock: int | None = Field(default=None, ge=1, le=100000)


def attachment(content, filename, media_type):
    return Response(content, media_type=media_type,
                    headers={'Content-Disposition': f"attachment; filename*=UTF-8''{quote(filename)}"})


@app.get(P + '/session')
def session(request: Request, response: Response):
    current = request.cookies.get('admin_csrf', '')
    value = current if re.fullmatch(r'[A-Za-z0-9_-]{43}', current) else secrets.token_urlsafe(32)
    response.set_cookie('admin_csrf', value, httponly=True, samesite='strict')
    return ok({'csrfToken': value})


@app.get(P + '/dashboard')
def dashboard():
    with read() as c:
        return ok(s.dashboard(c))


@app.get(P + '/blessings')
def blessings(page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=200),
              keyword: str = Query('', max_length=200), rarity: str = '', source: str = '', status: str = '',
              sort: str = 'id', order: str = 'desc'):
    conditions, params = ['1=1'], []
    if keyword:
        conditions.append('(content LIKE ? OR author LIKE ?)')
        params.extend([f'%{keyword}%', f'%{keyword}%'])
    for field, value in [('rarity', rarity), ('source', source), ('status', status)]:
        if value:
            conditions.append(f'{field}=?')
            params.append(value)
    where = ' AND '.join(conditions)
    sort = sort if sort in ('id', 'created_at', 'drawn_at', 'rarity') else 'id'
    direction = 'ASC' if order == 'asc' else 'DESC'
    with read() as c:
        total = run(c, f'SELECT COUNT(*) FROM blessings WHERE {where}', tuple(params)).scalar_one()
        items = many(c, f'SELECT * FROM blessings WHERE {where} ORDER BY {sort} {direction},id {direction} LIMIT ? OFFSET ?',
                     (*params, pageSize, (page - 1) * pageSize))
        return ok({'items': items, 'total': total})


@app.post(P + '/blessings')
def create_blessing(body: Blessing):
    with write() as c:
        values = s.validate_blessing(c, body.content, body.author, body.rarity)
        bid = s.insert_blessing(c, *values, 'MANUAL')
        log(c, 'BLESSING_CREATE', bid)
        return ok({'id': bid})


@app.patch(P + '/blessings/{bid}')
def edit_blessing(bid: int, body: BlessingPatch):
    patch = body.model_dump(exclude_none=True)
    with write() as c:
        old = one(c, 'SELECT * FROM blessings WHERE id=?', (bid,))
        if not old:
            s.fail('NOT_FOUND', '祝福不存在。', 404)
        if old['status'] != 'AVAILABLE':
            s.fail('REQUEST_CONFLICT', '只能编辑仍在奖池中的祝福。')
        if old['source'] == 'USER' and any(k in patch for k in ('content', 'author')):
            s.fail('REQUEST_CONFLICT', '用户提交的原始祝福和署名不能修改。')
        values = {**old, **patch}
        if any(k in patch for k in ('content', 'author')):
            content, author, rarity = s.validate_blessing(c, values['content'], values['author'], values['rarity'])
        else:
            # A type-only edit must not rewrite or revalidate immutable original text
            # against word/length settings that may have changed since submission.
            content, author, rarity = old['content'], old['author'], values['rarity']
        run(c, 'UPDATE blessings SET content=?,author=?,rarity=?,updated_at=? WHERE id=?', (content, author, rarity, now(), bid))
        log(c, 'BLESSING_EDIT', bid, ','.join(patch))
        return ok()


@app.delete(P + '/blessings/{bid}')
def delete_blessing(bid: int):
    s.delete_blessings([bid])
    return ok()


@app.post(P + '/blessings/batch-delete')
def batch_delete(body: Ids):
    s.delete_blessings(body.ids)
    return ok()


@app.post(P + '/imports/text/preview')
def preview_text(body: TextImport):
    rows = [dict(row=n, content=line, rarity=body.rarity, author=body.author)
            for n, line in enumerate(body.text.splitlines(), 1) if line.strip()]
    return ok(s.create_preview(rows, 'TEXT'))


@app.post(P + '/imports/excel/preview')
def preview_excel(file: UploadFile = File(...)):
    if not (file.filename or '').lower().endswith('.xlsx'):
        s.fail('INVALID_CONTENT', '请上传 .xlsx 文件。', 422)
    raw = file.file.read(5 * 1024 * 1024 + 1)
    return ok(s.create_preview(s.excel_rows(raw), 'EXCEL', file.filename or ''))


@app.post(P + '/imports/commit')
def commit(body: Batch):
    return ok(s.commit_import(body.batchId))


@app.get(P + '/imports/template')
def template():
    return attachment(s.workbook_bytes(['祝福内容', '祝福类型', '赠送者'],
                       [['愿你每天都能遇见一点小美好。', 'NORMAL', ''], ['愿你拥有闪闪发光的勇气。', 'HIDDEN', '小太阳']]),
                      '祝福导入模板.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def records(c, page, page_size, keyword, status, rarity='', start='', end='', all_rows=False):
    conditions, params = ['1=1'], []
    if keyword:
        conditions.append('(b.content LIKE ? OR d.content_snapshot LIKE ? OR b.author LIKE ?)')
        params.extend([f'%{keyword}%'] * 3)
    if status:
        conditions.append('p.status=?')
        params.append(status)
    if rarity:
        conditions.append('d.rarity_snapshot=?')
        params.append(rarity)
    if start:
        conditions.append('p.created_at>=?')
        params.append(start)
    if end:
        conditions.append('p.created_at<=?')
        params.append(end)
    base = ' FROM participations p JOIN blessings b ON b.id=p.submitted_blessing_id LEFT JOIN draw_records d ON d.participation_id=p.id WHERE ' + ' AND '.join(conditions)
    total = run(c, 'SELECT COUNT(*)' + base, tuple(params)).scalar_one()
    query = '''SELECT p.id,p.status,p.created_at,p.completed_at,b.content AS submitted_content,b.author AS submitted_author,
        d.content_snapshot AS result_content,d.author_snapshot AS result_author,d.rarity_snapshot AS rarity''' + base + ' ORDER BY p.created_at DESC'
    if not all_rows:
        query += ' LIMIT ? OFFSET ?'
        params.extend([page_size, (page - 1) * page_size])
    return {'items': many(c, query, tuple(params)), 'total': total}


@app.get(P + '/participations')
@app.get(P + '/draw-records')
def list_records(page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=200),
                 keyword: str = Query('', max_length=200), status: str = '', rarity: str = '', start: str = '', end: str = ''):
    with read() as c:
        return ok(records(c, page, pageSize, keyword, status, rarity, start, end))


@app.get(P + '/config')
def get_config():
    with read() as c:
        return ok(config(c))


@app.patch(P + '/config')
def patch_config(body: ConfigPatch):
    values = body.model_dump(exclude_none=True)
    for k in ('activity_name', 'description', 'organizer', 'card_footer'):
        if k in values:
            values[k] = s.normalized(values[k])
    if 'activity_name' in values and not values['activity_name']:
        s.fail('INVALID_CONTENT', '活动名称不能为空。', 422)
    if 'public_url' in values:
        values['public_url'] = values['public_url'].strip().rstrip('/')
        try:
            url = urlsplit(values['public_url'])
            url.port  # Validate malformed/non-numeric ports as a user error.
        except ValueError:
            s.fail('INVALID_CONTENT', '公网 HTTPS 地址格式不正确。', 422)
        if any(ch.isspace() or ord(ch) < 32 for ch in values['public_url']):
            s.fail('INVALID_CONTENT', '公网地址不能包含空白或控制字符。', 422)
        if values['public_url'] and (url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ('', '/')):
            s.fail('INVALID_CONTENT', '公网地址须为不含路径、查询参数和凭证的 HTTPS 根地址。', 422)
    with write() as c:
        merged = {**config(c), **values}
        if merged['min_length'] > merged['max_length']:
            s.fail('INVALID_CONTENT', '最少字数不能大于最多字数。', 422)
        if values:
            values['updated_at'] = now()
            run(c, 'UPDATE activity_config SET ' + ','.join(f'{k}=?' for k in values) + ' WHERE id=1', tuple(values.values()))
            log(c, 'CONFIG_UPDATE', detail=','.join(values))
        return ok(config(c))


@app.post(P + '/activity/reset')
def reset(body: Reset):
    return ok(s.reset(body.activityId, body.confirmName, body.force, body.acknowledgeLostOpportunities))


@app.post(P + '/activity/{action}')
def activity_action(action: str):
    return ok(s.transition(action))


@app.get(P + '/sensitive-words')
def words():
    with read() as c:
        return ok({'items': many(c, 'SELECT * FROM sensitive_words ORDER BY id DESC')})


@app.post(P + '/sensitive-words')
def add_word(body: Word):
    word = s.normalized(body.word)
    if not word:
        s.fail('INVALID_CONTENT', '敏感词不能为空。', 422)
    with write() as c:
        run(c, 'INSERT INTO sensitive_words(word,enabled,created_at) VALUES(?,1,?)', (word, now()))
        log(c, 'SENSITIVE_WORD_ADD')
        return ok()


@app.delete(P + '/sensitive-words/{wid}')
def delete_word(wid: int):
    with write() as c:
        run(c, 'DELETE FROM sensitive_words WHERE id=?', (wid,))
        log(c, 'SENSITIVE_WORD_DELETE', wid)
        return ok()


@app.get(P + '/qrcode')
def qr():
    with read() as c:
        url = config(c)['public_url']
    if not url:
        s.fail('INVALID_CONTENT', '请先在活动配置中填写公网 HTTPS 地址。', 422)
    output = io.BytesIO()
    qrcode.make(url).save(output, format='PNG')
    return attachment(output.getvalue(), '活动二维码.png', 'image/png')


@app.post(P + '/backups')
def backup_data():
    # Hold a write reservation for backup + audit coordination.
    with write() as c:
        path = backup('manual')
        log(c, 'BACKUP', path.name)
    return attachment(path.read_bytes(), path.name, 'application/vnd.sqlite3')


@app.get(P + '/operation-logs')
def operation_logs(page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=200)):
    with read() as c:
        return ok({'items': many(c, 'SELECT * FROM operation_logs ORDER BY id DESC LIMIT ? OFFSET ?', (pageSize, (page - 1) * pageSize)),
                   'total': run(c, 'SELECT COUNT(*) FROM operation_logs').scalar_one()})


@app.get(P + '/exports/{kind}')
def export(kind: str):
    with read() as c:
        if kind in ('all', 'remaining', 'contributions'):
            condition = {'all': '1=1', 'remaining': "status='AVAILABLE'", 'contributions': "source='USER'"}[kind]
            items = many(c, 'SELECT id,content,author,rarity,source,status,created_at,drawn_at FROM blessings WHERE ' + condition + ' ORDER BY id')
            headers = ['ID', '祝福内容', '赠送者', '类型', '来源', '状态', '创建时间 UTC', '抽取时间 UTC']
        elif kind == 'records':
            items = records(c, 1, 20, '', '', all_rows=True)['items']
            headers = ['参与ID', '状态', '提交时间 UTC', '完成时间 UTC', '提交祝福', '提交署名', '抽取结果', '赠送者', '类型']
        elif kind == 'statistics':
            items = [{'key': k, 'value': v} for k, v in s.dashboard(c).items()]
            headers = ['指标', '值']
        else:
            s.fail('NOT_FOUND', '没有找到该导出类型。', 404)
    raw = s.workbook_bytes(headers, [list(r.values()) for r in items])
    return attachment(raw, f'祝福数据-{kind}.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


mount_frontend(app, 'admin')
