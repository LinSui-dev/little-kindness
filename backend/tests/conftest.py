"""Isolated service fixtures. These tests never open the activity database."""
import secrets
from uuid import uuid4

import pytest
from sqlalchemy import create_engine

from backend.app import database as db
from backend.app import services as service


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / 'isolated.sqlite3'
    isolated = create_engine(f'sqlite:///{path.as_posix()}', connect_args={'check_same_thread': False})
    from sqlalchemy import event
    event.listen(isolated, 'connect', db.pragmas)
    monkeypatch.setattr(db, 'engine', isolated)
    monkeypatch.setattr(db, 'DB_PATH', path)
    monkeypatch.setattr(db, 'DATA', tmp_path)
    with isolated.connect() as c:
        c.exec_driver_sql('PRAGMA journal_mode=WAL')
        c.commit()
    with isolated.begin() as c:
        db.metadata.create_all(c)
        db.seed(c)
    with db.write() as c:
        db.run(c, 'UPDATE activity_config SET min_start_stock=1 WHERE id=1')
    yield db
    isolated.dispose()


@pytest.fixture
def pool(database):
    with database.write() as c:
        first = service.insert_blessing(c, '愿你拥有温暖而明亮的今天。', '种子赠送者', 'NORMAL', 'MANUAL')
        second = service.insert_blessing(c, '愿你勇敢走向自己喜欢的未来。', '隐藏赠送者', 'HIDDEN', 'IMPORT')
    service.transition('start')
    return first, second


@pytest.fixture
def request_factory(database):
    def build(content='愿你每天都能遇见一点小美好。', anonymous=True, author=''):
        with database.read() as c:
            activity_id = database.config(c)['activity_id']
        return dict(activityId=activity_id, requestId=str(uuid4()), content=content,
                    anonymous=anonymous, author=author), secrets.token_urlsafe(32)
    return build


@pytest.fixture
def api_clients(database, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.app import web
    from backend.app.admin_main import app as admin_app
    from backend.app.public_main import app as public_app
    monkeypatch.setattr(web, 'engine', database.engine)
    monkeypatch.setenv('ADMIN_PORT', '8001')
    monkeypatch.setenv('ADMIN_ORIGINS', '')
    with web._rate_lock:
        web._windows.clear()
    with TestClient(admin_app, base_url='http://127.0.0.1:8001') as admin, TestClient(public_app, base_url='http://127.0.0.1:8000') as public:
        csrf = admin.get('/api/v1/admin/session').json()['data']['csrfToken']
        admin.headers['X-CSRF-Token'] = csrf
        yield admin, public
