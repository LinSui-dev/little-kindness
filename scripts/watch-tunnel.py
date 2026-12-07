"""Observe the SSH tunnel URL and synchronize verified domain rotations.

Never restarts a live tunnel or clears business data/participation credentials.
"""
import json
import os
import re
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / '.runtime'
ASSIGNED = re.compile(r'^.*?\btunneled\b[^\r\n]*?(https://[a-z0-9.-]+\.(?:lhr\.life|localhost\.run))', re.MULTILINE)


def inspect():
    state = {'checkedAt': datetime.now(timezone.utc).isoformat(), 'healthy': False}
    try:
        assigned = ASSIGNED.findall((RUNTIME / 'fallback.out.log').read_text(encoding='utf-8', errors='replace'))
        if not assigned:
            raise RuntimeError('No assigned tunnel address found in the SSH log.')
        url = assigned[-1]
        state['publicUrl'] = url
        with urllib.request.urlopen(url + '/api/health', timeout=12) as response:
            payload = json.load(response)
        if payload.get('code') != 'OK' or payload.get('data', {}).get('service') != 'public':
            raise RuntimeError('The assigned address is not serving the public application.')
        current_file = RUNTIME / 'public-url.txt'
        current = current_file.read_text(encoding='utf-8-sig').strip() if current_file.exists() else ''
        if current != url:
            command = ['powershell.exe', '-NoProfile', '-File', str(ROOT / 'scripts/configure-public.ps1'), '-PublicUrl', url]
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=65,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            if completed.returncode:
                raise RuntimeError('Address changed but configuration failed; inspect the admin service and run start-online.ps1.')
            print(f'{state["checkedAt"]} Updated public address and QR code: {url}', flush=True)
            state['updated'] = True
        state['healthy'] = True
    except Exception as exc:
        state['error'] = f'{type(exc).__name__}: {exc}'
    target = RUNTIME / 'tunnel-health.json'
    temporary = RUNTIME / 'tunnel-health.tmp'
    temporary.write_text(json.dumps(state, indent=2), encoding='utf-8')
    temporary.replace(target)


if __name__ == '__main__':
    while True:
        try:
            inspect()
        except OSError as exc:
            print(f'Cannot save monitor state: {type(exc).__name__}', flush=True)
        time.sleep(20)
