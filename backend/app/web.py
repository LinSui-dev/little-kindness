from __future__ import annotations

import asyncio
import logging
import os
import re
import secrets
import time
from threading import Lock
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError, OperationalError, TimeoutError as PoolTimeoutError
from starlette.middleware.gzip import GZipMiddleware
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from .database import ROOT, backup, engine
from .services import BusinessError, fail

logger = logging.getLogger('blessing')


def ok(data=None):
    return {'code': 'OK', 'message': 'success', 'data': data if data is not None else {}}


def error(code, message, status):
    headers = {'Cache-Control': 'no-store'}
    if status in (429, 503):
        headers['Retry-After'] = '2'
    return JSONResponse({'code': code, 'message': message, 'data': {}}, status_code=status, headers=headers)


async def auto_backup():
    interval = max(1, int(os.getenv('AUTO_BACKUP_MINUTES', '10'))) * 60
    while True:
        await asyncio.sleep(interval)
        try:
            await run_in_threadpool(backup, 'auto')
        except Exception:
            logger.error('Automatic database backup failed; inspect disk space and permissions.')


def create_app(admin=False):
    @asynccontextmanager
    async def lifespan(app):
        # Migration is performed once by setup/start, before either service launches.
        with engine.connect() as c:
            c.exec_driver_sql('SELECT activity_id FROM activity_config WHERE id=1').one()
        task = asyncio.create_task(auto_backup()) if admin else None
        yield
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        engine.dispose()

    app = FastAPI(title='祝福交换 · ' + ('本机管理' if admin else '用户端'),
                  docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=800)

    @app.exception_handler(BusinessError)
    async def business_error(_, exc):
        return error(exc.code, exc.message, exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_, exc):
        # Never reflect submitted content or credentials into error responses/logs.
        return error('INVALID_CONTENT', '请求格式或字段不符合要求，请检查后重试。', 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_, exc):
        if exc.status_code == 404:
            return error('NOT_FOUND', '没有找到该页面或接口。', 404)
        return error('INVALID_CONTENT', '请求方法或格式不正确。', exc.status_code)

    @app.exception_handler(OperationalError)
    async def database_error(_, exc):
        if 'locked' in str(exc.orig).lower() or 'busy' in str(exc.orig).lower():
            return error('SERVER_BUSY', '访问较集中，请稍后使用原请求重试。', 503)
        return error('INTERNAL_ERROR', '数据服务暂不可用，请稍后重试。', 500)

    @app.exception_handler(IntegrityError)
    async def integrity_error(_, exc):
        return error('REQUEST_CONFLICT', '数据已发生变化，请刷新后重试。', 409)

    @app.exception_handler(PoolTimeoutError)
    async def pool_busy(_, exc):
        return error('SERVER_BUSY', '访问较集中，请稍后使用原请求重试。', 503)

    @app.exception_handler(Exception)
    async def unexpected(_, exc):
        logger.error('Request failed: %s', type(exc).__name__)
        return error('INTERNAL_ERROR', '暂时无法完成操作，请保留当前页面稍后重试。', 500)

    @app.middleware('http')
    async def guard(request: Request, call_next):
        host = request.headers.get('host', '')
        origin = request.headers.get('origin')
        if admin:
            port = os.getenv('ADMIN_PORT', '8001')
            hosts = {f'127.0.0.1:{port}', f'localhost:{port}', f'[::1]:{port}'}
            origins = {f'http://{h}' for h in hosts}
            origins.update(v.strip() for v in os.getenv('ADMIN_ORIGINS', '').split(',') if v.strip())
            if host not in hosts or (origin and origin not in origins):
                return error('FORBIDDEN', '管理后台仅允许本机同源访问。', 403)
            if request.method not in ('GET', 'HEAD', 'OPTIONS'):
                cookie, header = request.cookies.get('admin_csrf', ''), request.headers.get('x-csrf-token', '')
                if not cookie or not secrets.compare_digest(cookie, header):
                    return error('FORBIDDEN', '管理会话已失效，请刷新页面。', 403)
        elif origin:
            # The tunnel terminates HTTPS. Compare exact host; never trust a forwarded Host.
            try:
                parsed = urlsplit(origin)
            except ValueError:
                return error('FORBIDDEN', '来源地址不正确。', 403)
            if parsed.netloc != host or parsed.scheme not in ('http', 'https'):
                return error('FORBIDDEN', '不允许跨站访问。', 403)
        if request.method in ('POST', 'PATCH', 'PUT'):
            limit = 6 * 1024 * 1024 if admin and request.url.path.endswith('/imports/excel/preview') else (5 * 1024 * 1024 if admin and '/imports/' in request.url.path else 16384)
            try:
                if int(request.headers.get('content-length', '0')) > limit:
                    return error('INVALID_CONTENT', '请求内容过大。', 413)
            except ValueError:
                return error('INVALID_CONTENT', '请求头不正确。', 400)
            chunks, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    return error('INVALID_CONTENT', '请求内容过大。', 413)
                chunks.append(chunk)
            request._body = b''.join(chunks)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        elif request.url.path.startswith('/assets/') and response.status_code == 200:
            response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
        else:
            response.headers['Cache-Control'] = 'no-cache'
        return response

    @app.get('/api/health')
    def health():
        return ok({'service': 'admin' if admin else 'public'})

    return app


def mount_frontend(app, name):
    directory = ROOT / 'frontend' / name / 'dist'
    if directory.is_dir():
        app.mount('/', StaticFiles(directory=directory, html=True), name='frontend')
    else:
        @app.get('/')
        def missing_frontend():
            return error('NOT_BUILT', '前端尚未构建，请先运行 scripts/build.ps1。', 503)


_windows = defaultdict(deque)
_rate_lock = Lock()


def token(authorization: str = Header(default='')):
    if not authorization.startswith('Bearer '):
        fail('INVALID_TOKEN', '缺少参与凭证，请从首页重新进入。', 401)
    value = authorization[7:]
    if not re.fullmatch(r'[A-Za-z0-9_-]{22,128}', value):
        fail('INVALID_TOKEN', '参与凭证格式不正确。', 401)
    from .services import digest
    key, stamp = digest(value), time.monotonic()
    with _rate_lock:
        window = _windows[key]
        while window and window[0] <= stamp - 1:
            window.popleft()
        if len(window) >= 5:
            fail('RATE_LIMITED', '操作稍快了些，请稍后重试。', 429)
        window.append(stamp)
        if len(_windows) > 10000:
            for old in list(_windows):
                if not _windows[old] or _windows[old][-1] < stamp - 60:
                    del _windows[old]
    return value
