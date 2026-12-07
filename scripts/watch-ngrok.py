"""Fixed-domain supervision. No account secrets are read or printed here.

Local checks do not consume ngrok's public request quota. Public probes are off
by default; when enabled, run every thirty minutes (five on failure). Only exited owned processes are
restarted. A live but disconnected agent handles its own network reconnection.
"""
import ctypes
from ctypes import wintypes
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / '.runtime'
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))
DOMAIN = re.compile(r'[a-z0-9-]+\.ngrok-free\.(app|dev)')


def now():
    return datetime.now(timezone.utc).isoformat()


def settings():
    values = {}
    for line in (ROOT / '.env').read_text(encoding='utf-8-sig').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip().strip('"\'')
    return values


def process_matches(name):
    try:
        record = json.loads((RUNTIME / (name + '.json')).read_text(encoding='utf-8-sig'))
        if os.name != 'nt':
            return False
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        handle = kernel.OpenProcess(0x1000, False, int(record['id']))
        if not handle:
            return False
        try:
            created, exited, system, user = [wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(system), ctypes.byref(user)):
                return False
            started = (created.dwHighDateTime << 32) + created.dwLowDateTime + 504911232000000000
            size = wintypes.DWORD(32768)
            path = ctypes.create_unicode_buffer(size.value)
            if not kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                return False
            return started == int(record['started']) and os.path.normcase(path.value) == os.path.normcase(record['executable']) and exited.dwHighDateTime == 0 and exited.dwLowDateTime == 0
        finally:
            kernel.CloseHandle(handle)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def health(url, local=False):
    if not local:
        config = settings()
        proxy = config.get('NGROK_HEALTH_PROXY', config.get('FREE_TUNNEL_PROXY', ''))
        # DNS resolution can ignore a socket timeout. Isolate public probes so
        # a stalled lookup cannot block process supervision indefinitely.
        command = [getattr(sys, '_base_executable', sys.executable), str(Path(__file__).resolve()), '--probe', url, proxy]
        try:
            result = subprocess.run(command, capture_output=True, timeout=16,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            return result.returncode == 0 and json.loads(result.stdout).get('healthy') is True
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return False
    request = urllib.request.Request(url + '/api/health', headers={'ngrok-skip-browser-warning': '1'})
    response = LOCAL.open(request, timeout=4)
    with response:
        payload = json.load(response)
    return payload.get('code') == 'OK' and payload.get('data', {}).get('service') in ('public', 'admin')


def restart(name):
    script = 'start-ngrok.ps1' if name == 'ngrok' else 'restart-service.ps1'
    args = [] if name == 'ngrok' else ['-Service', name]
    result = subprocess.run(['powershell.exe', '-NoProfile', '-File', str(ROOT / 'scripts' / script), *args],
                            cwd=ROOT, capture_output=True, timeout=90,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    return result.returncode == 0


class Supervisor:
    def __init__(self):
        self.next_restart = {}
        self.failures = {}
        self.next_probe = 0
        self.remote_ok = False
        self.remote_checked = None

    def inspect(self):
        config = settings()
        domain = config.get('NGROK_DOMAIN', '')
        if not DOMAIN.fullmatch(domain):
            raise RuntimeError('Configure the assigned free ngrok domain locally first.')
        url = 'https://' + domain
        tick = time.monotonic()
        state = {'provider': 'ngrok', 'checkedAt': now(), 'publicUrl': url, 'processes': {}, 'healthy': False}
        for name in ('public', 'admin', 'ngrok'):
            alive = process_matches(name)
            if not alive and tick >= self.next_restart.get(name, 0):
                try:
                    recovered = restart(name)
                except (OSError, subprocess.TimeoutExpired):
                    recovered = False
                self.failures[name] = 0 if recovered else self.failures.get(name, 0) + 1
                self.next_restart[name] = time.monotonic() + min(300, 10 * 2 ** min(self.failures[name], 5))
                alive = process_matches(name)
                if name == 'ngrok':
                    self.next_probe = 0
            state['processes'][name] = alive
        local_ok = False
        try:
            local_ok = health('http://127.0.0.1:' + config.get('PUBLIC_PORT', '8000'), local=True)
        except Exception:
            pass
        public_probes = config.get('NGROK_PUBLIC_PROBES', '0') == '1'
        if public_probes and time.monotonic() >= self.next_probe:
            try:
                self.remote_ok = health(url)
            except Exception:
                self.remote_ok = False
            self.remote_checked = now()
            self.next_probe = time.monotonic() + (1800 if self.remote_ok else 300)
        state.update(localHealthy=local_ok, publicReachable=self.remote_ok if public_probes else None,
                     publicCheckedAt=self.remote_checked, publicProbesEnabled=public_probes,
                     publicProbeIntervalSeconds=1800 if public_probes else None,
                     healthy=all(state['processes'].values()) and local_ok and (self.remote_ok if public_probes else True))
        temporary = RUNTIME / 'tunnel-health.tmp'
        temporary.write_text(json.dumps(state, indent=2), encoding='utf-8')
        temporary.replace(RUNTIME / 'tunnel-health.json')
        return state


if __name__ == '__main__' and len(sys.argv) > 1 and sys.argv[1] == '--probe':
    try:
        url, proxy = sys.argv[2], sys.argv[3]
        request = urllib.request.Request(url + '/api/health', headers={'ngrok-skip-browser-warning': '1'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({'http': proxy, 'https': proxy} if proxy else {}))
        with opener.open(request, timeout=12) as response:
            payload = json.load(response)
        healthy = payload.get('code') == 'OK' and payload.get('data', {}).get('service') == 'public'
        print(json.dumps({'healthy': healthy}))
        sys.exit(0 if healthy else 1)
    except Exception:
        print('{"healthy": false}')
        sys.exit(1)

if __name__ == '__main__':
    supervisor = Supervisor()
    while True:
        try:
            supervisor.inspect()
        except Exception as exc:
            print(f'{now()} Fixed-domain supervision error: {type(exc).__name__}', flush=True)
        time.sleep(10)
