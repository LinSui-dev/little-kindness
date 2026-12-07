"""Local HTTP burst checks against disposable services and a disposable database.

Never targets the user's activity, public URL or tunnel. Reproduce from repo root:
    .venv/Scripts/python.exe tests/load/run_load.py
"""
import asyncio
import json
import os
import re
import secrets
import socket
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / '.runtime' / ('load-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
RUN.mkdir(parents=True)
REPORT = {'scope': 'Isolated local Uvicorn HTTP services; not public tunnel or real phones', 'runDirectory': str(RUN), 'stages': []}


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def percentile(values, quantile):
    values = sorted(values)
    return round(values[min(len(values) - 1, int((len(values) - 1) * quantile))], 2) if values else None


async def burst(name, operations, expected=(200,)):
    release = asyncio.Event()
    async def execute(operation):
        await release.wait()
        start = time.perf_counter()
        try:
            response = await operation()
            status = response.status_code
            value = response.json() if response.headers.get('content-type', '').startswith('application/json') else None
            return {'status': status, 'milliseconds': (time.perf_counter() - start) * 1000, 'value': value}
        except Exception as exc:
            return {'status': type(exc).__name__, 'milliseconds': (time.perf_counter() - start) * 1000, 'value': None}
    tasks = [asyncio.create_task(execute(op)) for op in operations]
    await asyncio.sleep(0)
    start = time.perf_counter()
    release.set()
    results = await asyncio.gather(*tasks)
    times = [r['milliseconds'] for r in results]
    statuses = Counter(str(r['status']) for r in results)
    stage = {'name': name, 'requestsOrSessions': len(operations), 'elapsedSeconds': round(time.perf_counter() - start, 3),
             'statuses': dict(statuses), 'expectedResponses': sum(r['status'] in expected for r in results),
             'p50Ms': percentile(times, .5), 'p95Ms': percentile(times, .95), 'p99Ms': percentile(times, .99)}
    REPORT['stages'].append(stage)
    print(json.dumps(stage), flush=True)
    return results


async def run(public_port, admin_port):
    public_url, admin_url = f'http://127.0.0.1:{public_port}', f'http://127.0.0.1:{admin_port}'
    REPORT['publicPort'], REPORT['adminPort'] = public_port, admin_port
    async with httpx.AsyncClient(base_url=public_url, trust_env=False, timeout=30,
                                limits=httpx.Limits(max_connections=600, max_keepalive_connections=600)) as client, \
            httpx.AsyncClient(base_url=admin_url, trust_env=False, timeout=30) as admin:
        for _ in range(100):
            try:
                if (await client.get('/api/health')).status_code == 200 and (await admin.get('/api/health')).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            await asyncio.sleep(.1)
        else:
            raise RuntimeError('Disposable services did not become ready; inspect the isolated server logs')
        csrf = (await admin.get('/api/v1/admin/session')).json()['data']['csrfToken']
        admin.headers['X-CSRF-Token'] = csrf
        started = await admin.post('/api/v1/admin/activity/start')
        started.raise_for_status()
        activity = (await client.get('/api/v1/public/activity')).json()['data']
        html = (await client.get('/')).text
        assets = re.findall(r'(?:src|href)="(/assets/[^\"]+)"', html)
        if not assets:
            raise RuntimeError('Build the user frontend first; no first-load assets found')
        REPORT['firstVisitAssets'] = assets

        async def visit():
            response = await client.get('/')
            asset_responses = await asyncio.gather(*(client.get(asset) for asset in assets))
            if any(r.status_code != 200 for r in asset_responses):
                return next(r for r in asset_responses if r.status_code != 200)
            return response
        await burst('200 synchronized first visits (HTML + all entry JS/CSS)', [visit for _ in range(200)])

        submitted, completed, recovered = [], [], 0
        def new_entry(index):
            token = secrets.token_urlsafe(32)
            return {'headers': {'Authorization': 'Bearer ' + token, 'Origin': public_url},
                    'body': {'activityId': activity['activityId'], 'requestId': str(uuid4()),
                             'content': f'隔离并发祝福 {index}：愿你每天都能遇见小小的美好。', 'anonymous': True, 'author': ''}}

        async def recover(entry, path, body=None):
            nonlocal recovered
            for _ in range(3):
                await asyncio.sleep(2)
                response = await client.post(path, headers=entry['headers'], json=body)
                if response.status_code == 200:
                    recovered += 1
                    return response
                if response.status_code not in (429, 503):
                    return response
            return response

        async def submit_batch(entries, name):
            results = await burst(name, [lambda e=e: client.post('/api/v1/public/participations', headers=e['headers'], json=e['body']) for e in entries])
            accepted = []
            for entry, result in zip(entries, results):
                if result['status'] == 200:
                    accepted.append(entry)
                elif result['status'] in (429, 503):
                    response = await recover(entry, '/api/v1/public/participations', entry['body'])
                    if response.status_code == 200:
                        accepted.append(entry)
            submitted.extend(accepted)
            return accepted

        async def draw_batch(entries, name):
            results = await burst(name, [lambda e=e: client.post('/api/v1/public/participations/draw', headers=e['headers']) for e in entries])
            for entry, result in zip(entries, results):
                if result['status'] == 200:
                    completed.append(entry)
                elif result['status'] in (429, 503):
                    response = await recover(entry, '/api/v1/public/participations/draw')
                    if response.status_code == 200:
                        completed.append(entry)

        for cycle in range(5):
            entries = [new_entry(cycle * 200 + i) for i in range(200)]
            accepted = await submit_batch(entries, f'cycle {cycle + 1}: 200 synchronized submissions')
            await draw_batch(accepted, f'cycle {cycle + 1}: 200 synchronized draws')

        pending = await submit_batch([new_entry(1000 + i) for i in range(200)], 'prepare mixed scenario: 200 submissions')
        mixed_new = [new_entry(1200 + i) for i in range(100)]
        mixed_draw = pending[:100]
        async def admin_read():
            return await admin.get('/api/v1/admin/dashboard')
        results = await burst('200 mixed requests + concurrent admin reads',
            [lambda e=e: client.post('/api/v1/public/participations/draw', headers=e['headers']) for e in mixed_draw] +
            [lambda e=e: client.post('/api/v1/public/participations', headers=e['headers'], json=e['body']) for e in mixed_new] +
            [admin_read for _ in range(5)])
        for entry, result in zip(mixed_draw, results[:len(mixed_draw)]):
            if result['status'] == 200:
                completed.append(entry)
        newly_accepted = [e for e, result in zip(mixed_new, results[len(mixed_draw):len(mixed_draw) + 100]) if result['status'] == 200]
        submitted.extend(newly_accepted)
        await draw_batch(pending[100:] + newly_accepted, 'complete mixed scenario remaining opportunities')

        repeat = new_entry(1500)
        response = await client.post('/api/v1/public/participations', json=repeat['body'], headers=repeat['headers'])
        response.raise_for_status()
        submitted.append(repeat)
        repeated = await burst('200 identical-token draws (rate limiting expected)',
            [lambda: client.post('/api/v1/public/participations/draw', headers=repeat['headers']) for _ in range(200)], expected=(200, 429))
        successful = [r['value']['data'] for r in repeated if r['status'] == 200]
        REPORT['identicalTokenSameResult'] = bool(successful) and all(r == successful[0] for r in successful)
        if successful:
            completed.append(repeat)
        REPORT['acceptedSubmissions'] = len(submitted)
        REPORT['completedInClient'] = len(completed)
        REPORT['recoveredAfterRetry'] = recovered
        REPORT['dashboard'] = (await admin.get('/api/v1/admin/dashboard')).json()['data']


def main():
    env = os.environ.copy()
    env['BLESSING_DATA_DIR'] = str(RUN / 'database')
    public_port, admin_port = free_port(), free_port()
    while admin_port == public_port:
        admin_port = free_port()
    env['PUBLIC_PORT'], env['ADMIN_PORT'] = str(public_port), str(admin_port)
    env['AUTO_BACKUP_MINUTES'] = '60'
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    processes, handles = [], []
    try:
        subprocess.run([sys.executable, '-m', 'backend.app.database'], cwd=ROOT, env=env, check=True, creationflags=flags)
        subprocess.run([sys.executable, '-m', 'backend.app.seed_demo'], cwd=ROOT, env=env, check=True, creationflags=flags)
        for name, port in [('public', public_port), ('admin', admin_port)]:
            output = (RUN / f'{name}.log').open('w', encoding='utf-8')
            handles.append(output)
            processes.append(subprocess.Popen([sys.executable, '-m', 'uvicorn', f'backend.app.{name}_main:app', '--host', '127.0.0.1', '--port', str(port), '--no-access-log'],
                                              cwd=ROOT, env=env, stdout=output, stderr=output, creationflags=flags))
        asyncio.run(run(public_port, admin_port))
        with closing(sqlite3.connect(RUN / 'database/blessings.sqlite3')) as db:
            queries = {
                'duplicateBlessingResults': 'SELECT blessing_id FROM draw_records GROUP BY blessing_id HAVING COUNT(*)>1',
                'duplicateParticipationResults': 'SELECT participation_id FROM draw_records GROUP BY participation_id HAVING COUNT(*)>1',
                'selfDraws': 'SELECT d.id FROM draw_records d JOIN participations p ON d.participation_id=p.id WHERE d.blessing_id=p.submitted_blessing_id',
                'missingCompletedResults': "SELECT p.id FROM participations p LEFT JOIN draw_records d ON p.id=d.participation_id WHERE p.status='COMPLETED' AND d.id IS NULL",
                'foreignKeyErrors': 'PRAGMA foreign_key_check',
            }
            REPORT['consistencyViolations'] = {name: len(db.execute(sql).fetchall()) for name, sql in queries.items()}
            REPORT['integrity'] = db.execute('PRAGMA integrity_check').fetchone()[0]
            REPORT['databaseParticipations'] = db.execute('SELECT COUNT(*) FROM participations').fetchone()[0]
            REPORT['databaseDraws'] = db.execute('SELECT COUNT(*) FROM draw_records').fetchone()[0]
        REPORT['passed'] = (
            all(stage['expectedResponses'] == stage['requestsOrSessions'] for stage in REPORT['stages'])
            and REPORT['acceptedSubmissions'] >= 1000
            and REPORT['acceptedSubmissions'] == REPORT['completedInClient'] == REPORT['databaseParticipations'] == REPORT['databaseDraws']
            and REPORT['identicalTokenSameResult']
            and not any(REPORT['consistencyViolations'].values())
            and REPORT['integrity'] == 'ok'
            and REPORT['dashboard']['pending'] == 0
            and REPORT['dashboard']['reserve'] >= 1
        )
        if not REPORT['passed']:
            raise RuntimeError('The isolated HTTP burst acceptance checks failed; inspect report.json')
    except Exception as exc:
        REPORT['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for handle in handles:
            handle.close()
        (RUN / 'report.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding='utf-8')
        print('Report: ' + str(RUN / 'report.json'), flush=True)


if __name__ == '__main__':
    main()
