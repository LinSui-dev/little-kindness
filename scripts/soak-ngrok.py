"""Read-only fixed-entry load and soak check; never creates participations.

One 200-session first-load check uses about 600 requests; a one-hour probe every
15 seconds adds about 240. HTML uses ngrok's documented provider header, so this
does not replace a real phone's first-visit warning/WeChat compatibility check.
"""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]


def percentile(values, fraction):
    values = sorted(values)
    return round(values[min(len(values) - 1, int((len(values) - 1) * fraction))], 2) if values else None


async def main(args):
    config = {}
    for line in (ROOT / '.env').read_text(encoding='utf-8-sig').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            config[key.strip()] = value.strip()
    domain = config.get('NGROK_DOMAIN', '')
    if not re.fullmatch(r'[a-z0-9-]+\.ngrok-free\.(app|dev)', domain):
        raise RuntimeError('Configure the assigned free fixed domain first.')
    url = 'https://' + domain
    folder = ROOT / '.runtime' / ('ngrok-soak-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir(parents=True)
    report = {'publicUrl': url, 'startedAt': datetime.now(timezone.utc).isoformat(), 'completed': False,
              'readOnly': True, 'providerHeaderUsed': True, 'requestedSeconds': args.seconds,
              'probeIntervalSeconds': args.interval, 'probes': []}

    def save():
        path = folder / 'report.tmp'
        path.write_text(json.dumps(report, indent=2), encoding='utf-8')
        path.replace(folder / 'report.json')

    (ROOT / '.runtime/ngrok-soak-latest.txt').write_text(str(folder / 'report.json'), encoding='utf-8')
    save()
    try:
        async with httpx.AsyncClient(timeout=30, headers={'ngrok-skip-browser-warning': '1'},
                                     limits=httpx.Limits(max_connections=600, max_keepalive_connections=200)) as client:
            initial = await client.get(url + '/')
            initial.raise_for_status()
            assets = re.findall(r'(?:src|href)="(/assets/[^\"]+)"', initial.text)
            if not assets:
                raise RuntimeError('The fixed endpoint did not return the expected H5 entry.')
            release = asyncio.Event()

            async def visit():
                await release.wait()
                started = time.perf_counter()
                try:
                    page = await client.get(url + '/')
                    resources = await asyncio.gather(*(client.get(url + asset) for asset in assets))
                    statuses = [page.status_code, *[r.status_code for r in resources]]
                    return {'ok': all(s == 200 for s in statuses), 'statuses': statuses,
                            'milliseconds': (time.perf_counter() - started) * 1000}
                except Exception as exc:
                    return {'ok': False, 'error': type(exc).__name__, 'milliseconds': (time.perf_counter() - started) * 1000}

            if args.users:
                tasks = [asyncio.create_task(visit()) for _ in range(args.users)]
                await asyncio.sleep(0)
                release.set()
                visits = await asyncio.gather(*tasks)
                times = [v['milliseconds'] for v in visits]
                report['firstVisits'] = {'sessions': args.users, 'success': sum(v['ok'] for v in visits),
                    'statuses': dict(Counter(str(s) for v in visits for s in v.get('statuses', []))),
                    'errors': dict(Counter(v['error'] for v in visits if 'error' in v)),
                    'p50Ms': percentile(times, .5), 'p95Ms': percentile(times, .95), 'p99Ms': percentile(times, .99)}
                print(json.dumps(report['firstVisits']), flush=True)
                save()
            # Start the hour after the burst, so session loading is reported separately.
            started = time.monotonic()
            report['soakStartedAt'] = datetime.now(timezone.utc).isoformat()
            while time.monotonic() - started < args.seconds:
                tick = time.perf_counter()
                probe = {'at': datetime.now(timezone.utc).isoformat(), 'ok': False}
                try:
                    response = await client.get(url + '/api/health')
                    probe['status'] = response.status_code
                    payload = response.json()
                    probe['ok'] = response.status_code == 200 and payload.get('code') == 'OK' and payload.get('data', {}).get('service') == 'public'
                except Exception as exc:
                    probe['error'] = type(exc).__name__
                probe['milliseconds'] = round((time.perf_counter() - tick) * 1000, 2)
                report['probes'].append(probe)
                report['elapsedSeconds'] = round(time.monotonic() - started, 2)
                report['successfulProbes'] = sum(p['ok'] for p in report['probes'])
                save()
                remaining = args.seconds - (time.monotonic() - started)
                if remaining > 0:
                    await asyncio.sleep(min(args.interval, remaining))
            report['completed'] = True
            report['elapsedSeconds'] = round(time.monotonic() - started, 2)
            report['allSampledProbesPassed'] = bool(report['probes']) and all(p['ok'] for p in report['probes'])
            report['finishedAt'] = datetime.now(timezone.utc).isoformat()
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        save()
        print(str(folder / 'report.json'), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=int, default=3600)
    parser.add_argument('--interval', type=int, default=15)
    parser.add_argument('--users', type=int, default=200)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 7200 or not 5 <= args.interval <= 300 or not 0 <= args.users <= 200:
        parser.error('seconds 1..7200; interval 5..300; users 0..200')
    asyncio.run(main(args))
