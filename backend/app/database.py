"""Shared schema and short serialized SQLite transactions for both processes."""
from __future__ import annotations

import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import (CheckConstraint, Column, ForeignKey, Index, Integer,
                        MetaData, String, Table, Text, create_engine, event)

ROOT = Path(__file__).resolve().parents[2]
_data_setting = Path(os.getenv('BLESSING_DATA_DIR', 'data'))
DATA = (_data_setting if _data_setting.is_absolute() else ROOT / _data_setting).resolve()
DATA.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / 'blessings.sqlite3'
engine = create_engine(f'sqlite:///{DB_PATH.as_posix()}', pool_size=4, max_overflow=0, pool_timeout=2,
                       connect_args={'check_same_thread': False, 'timeout': 1})


@event.listens_for(engine, 'connect')
def pragmas(connection, _):
    connection.execute('PRAGMA foreign_keys=ON')
    connection.execute('PRAGMA busy_timeout=1000')
    connection.execute('PRAGMA synchronous=FULL')


metadata = MetaData()
blessings = Table('blessings', metadata,
    Column('id', Integer, primary_key=True), Column('content', Text, nullable=False),
    Column('author', Text, nullable=False), Column('rarity', String, nullable=False),
    Column('source', String, nullable=False), Column('status', String, nullable=False),
    Column('import_batch_id', String, ForeignKey('import_batches.id')),
    Column('created_at', String, nullable=False), Column('updated_at', String, nullable=False),
    Column('drawn_at', String), Column('removed_at', String),
    CheckConstraint("rarity IN ('NORMAL','HIDDEN')"),
    CheckConstraint("source IN ('MANUAL','IMPORT','USER')"),
    CheckConstraint("status IN ('AVAILABLE','DRAWN','REMOVED')"))
participations = Table('participations', metadata,
    Column('id', String, primary_key=True),
    Column('submitted_blessing_id', Integer, ForeignKey('blessings.id'), unique=True, nullable=False),
    Column('token_hash', String, unique=True, nullable=False),
    Column('request_id', String, unique=True, nullable=False), Column('request_hash', String, nullable=False),
    Column('status', String, nullable=False), Column('created_at', String, nullable=False),
    Column('completed_at', String), CheckConstraint("status IN ('PENDING','COMPLETED')"))
draw_records = Table('draw_records', metadata,
    Column('id', Integer, primary_key=True),
    Column('participation_id', String, ForeignKey('participations.id'), unique=True, nullable=False),
    Column('blessing_id', Integer, ForeignKey('blessings.id'), unique=True, nullable=False),
    *[Column(k, Text, nullable=False) for k in ('content_snapshot','author_snapshot','rarity_snapshot',
                                              'activity_name_snapshot','card_footer_snapshot')],
    Column('created_at', String, nullable=False))
activity_config = Table('activity_config', metadata,
    Column('id', Integer, primary_key=True), Column('activity_id', String, nullable=False),
    *[Column(k, Text, nullable=False) for k in ('activity_name','description','organizer','status','public_url','card_footer')],
    *[Column(k, Integer, nullable=False) for k in ('min_length','max_length','max_author_length','min_start_stock','warning_stock')],
    Column('started_at', String), Column('ended_at', String), Column('updated_at', String, nullable=False),
    CheckConstraint('id=1'), CheckConstraint("status IN ('NOT_STARTED','RUNNING','PAUSED','ENDED')"),
    CheckConstraint('min_length>=1 AND max_length>=min_length AND max_length<=2000'),
    CheckConstraint('max_author_length>=1 AND max_author_length<=100'),
    CheckConstraint('min_start_stock>=1 AND warning_stock>=1'))
sensitive_words = Table('sensitive_words', metadata,
    Column('id', Integer, primary_key=True), Column('word', Text, unique=True, nullable=False),
    Column('enabled', Integer, nullable=False), Column('created_at', String, nullable=False))
import_batches = Table('import_batches', metadata,
    Column('id', String, primary_key=True), Column('import_type', String, nullable=False),
    Column('filename', Text, nullable=False), Column('total_count', Integer, nullable=False),
    Column('success_count', Integer, nullable=False), Column('failed_count', Integer, nullable=False),
    Column('payload', Text, nullable=False), Column('status', String, nullable=False),
    Column('created_at', String, nullable=False), CheckConstraint("status IN ('PREVIEW','COMMITTED')"))
operation_logs = Table('operation_logs', metadata,
    Column('id', Integer, primary_key=True), Column('action', String, nullable=False),
    Column('target_type', String, nullable=False), Column('target_id', String, nullable=False),
    Column('detail', Text, nullable=False), Column('created_at', String, nullable=False))
Index('ix_blessing_status_rarity', blessings.c.status, blessings.c.rarity)
Index('ix_blessing_source', blessings.c.source)
Index('ix_blessing_created', blessings.c.created_at)
Index('ix_participation_status_created', participations.c.status, participations.c.created_at)
Index('ix_draw_created', draw_records.c.created_at)


def now():
    return datetime.now(timezone.utc).isoformat()


def run(c, sql, params=()):
    return c.exec_driver_sql(sql, params)


def one(c, sql, params=()):
    row = run(c, sql, params).mappings().first()
    return dict(row) if row is not None else None


def many(c, sql, params=()):
    return [dict(r) for r in run(c, sql, params).mappings()]


@contextmanager
def read():
    # Explicit BEGIN gives all SELECTs in one response the same WAL snapshot.
    # sqlite3's legacy transaction mode does not begin a transaction for SELECT.
    with engine.connect() as c:
        run(c, 'BEGIN')
        try:
            yield c
        finally:
            c.rollback()


@contextmanager
def write():
    # Fail with a retryable SERVER_BUSY rather than risk partial business writes.
    with engine.connect() as c:
        run(c, 'BEGIN IMMEDIATE')
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise


def config(c):
    return one(c, 'SELECT * FROM activity_config WHERE id=1')


def stock(c):
    values = one(c, '''SELECT
        (SELECT COUNT(*) FROM blessings WHERE status='AVAILABLE') AS available,
        (SELECT COUNT(*) FROM participations WHERE status='PENDING') AS pending''')
    s, p = values['available'], values['pending']
    return {'available': s, 'pending': p, 'reserve': s - p}


def log(c, action, target='', detail=''):
    run(c, 'INSERT INTO operation_logs(action,target_type,target_id,detail,created_at) VALUES(?,?,?,?,?)',
        (action, 'activity', str(target), detail, now()))


def seed(c):
    if config(c):
        return
    c.execute(activity_config.insert().values(
        id=1, activity_id=str(uuid4()), activity_name='把温柔，传给下一个人',
        description='写下一句祝福，交换一份来自陌生人的小小善意。', organizer='',
        status='NOT_STARTED', public_url='', card_footer='愿这份小小的善意，陪你走过今天。',
        min_length=5, max_length=200, max_author_length=20, min_start_stock=200, warning_stock=50,
        started_at=None, ended_at=None, updated_at=now()))


def backup(label='manual'):
    if not DB_PATH.is_file():
        raise RuntimeError('Initialize the database before creating a backup.')
    folder = DATA / 'backups'
    folder.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    dest = folder / f'{stamp}-{label}-{uuid4().hex[:6]}.sqlite3'
    try:
        # The sqlite3 connection context manager commits but does not close handles.
        # Explicit closing is necessary before cleanup/restoration on Windows.
        with closing(sqlite3.connect(DB_PATH.as_uri() + '?mode=ro', uri=True)) as src, closing(sqlite3.connect(dest)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('Backup integrity check failed')
        return dest
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


def migrate():
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(ROOT / 'alembic.ini'))
    cfg.set_main_option('script_location', str(ROOT / 'backend' / 'migrations'))
    command.upgrade(cfg, 'head')


if __name__ == '__main__':
    migrate()
