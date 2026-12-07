import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest


@pytest.fixture
def watcher(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[2] / 'scripts/watch-tunnel.py'
    spec = importlib.util.spec_from_file_location('isolated_tunnel_watch', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'RUNTIME', tmp_path)
    (tmp_path / 'public-url.txt').write_text('https://old.app.lhr.life', encoding='utf-8')
    (tmp_path / 'fallback.out.log').write_text(
        'old.app.lhr.life tunneled with tls termination, https://old.app.lhr.life\n'
        'new.app.lhr.life tunneled with tls termination, https://new.app.lhr.life\n'
        'Paid plans get priority bandwidth: https://admin.localhost.run\n', encoding='utf-8')
    return module


def test_rotation_uses_assigned_domain_not_advertisement(watcher, monkeypatch):
    calls = []
    monkeypatch.setattr(watcher.urllib.request, 'urlopen', lambda url, **kw: io.BytesIO(b'{"code":"OK","data":{"service":"public"}}'))
    def configure(command, **kwargs):
        calls.append(command)
        (watcher.RUNTIME / 'public-url.txt').write_text(command[-1], encoding='utf-8')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(watcher.subprocess, 'run', configure)
    watcher.inspect()
    state = json.loads((watcher.RUNTIME / 'tunnel-health.json').read_text())
    assert state['publicUrl'] == 'https://new.app.lhr.life'
    assert state['healthy'] and state['updated']
    assert len(calls) == 1
    assert calls[0][-1] == 'https://new.app.lhr.life'


def test_same_domain_does_not_rewrite_qr_or_restart_tunnel(watcher, monkeypatch):
    (watcher.RUNTIME / 'public-url.txt').write_text('https://new.app.lhr.life')
    monkeypatch.setattr(watcher.urllib.request, 'urlopen', lambda url, **kw: io.BytesIO(b'{"code":"OK","data":{"service":"public"}}'))
    monkeypatch.setattr(watcher.subprocess, 'run', lambda *a, **kw: pytest.fail('Stable URL must not run a configuration command'))
    watcher.inspect()
    state = json.loads((watcher.RUNTIME / 'tunnel-health.json').read_text())
    assert state['healthy']
    assert not state.get('updated')


def test_unreachable_new_domain_preserves_previous_entry(watcher, monkeypatch):
    def unavailable(url, **kwargs):
        raise HTTPError(url, 404, 'no tunnel', {}, None)
    monkeypatch.setattr(watcher.urllib.request, 'urlopen', unavailable)
    monkeypatch.setattr(watcher.subprocess, 'run', lambda *a, **kw: pytest.fail('An unverified URL must not replace the current entry'))
    watcher.inspect()
    assert (watcher.RUNTIME / 'public-url.txt').read_text() == 'https://old.app.lhr.life'
    state = json.loads((watcher.RUNTIME / 'tunnel-health.json').read_text())
    assert not state['healthy'] and '404' in state['error']


def test_service_provider_page_is_not_a_valid_health_response(watcher, monkeypatch):
    monkeypatch.setattr(watcher.urllib.request, 'urlopen', lambda url, **kw: io.BytesIO(b'{"code":"OK","data":{"service":"admin"}}'))
    monkeypatch.setattr(watcher.subprocess, 'run', lambda *a, **kw: pytest.fail('Wrong target must not update the QR code'))
    watcher.inspect()
    assert not json.loads((watcher.RUNTIME / 'tunnel-health.json').read_text())['healthy']


def test_failed_configuration_is_reported_for_retry(watcher, monkeypatch):
    monkeypatch.setattr(watcher.urllib.request, 'urlopen', lambda url, **kw: io.BytesIO(b'{"code":"OK","data":{"service":"public"}}'))
    monkeypatch.setattr(watcher.subprocess, 'run', lambda *a, **kw: SimpleNamespace(returncode=1))
    watcher.inspect()
    state = json.loads((watcher.RUNTIME / 'tunnel-health.json').read_text())
    assert not state['healthy']
    assert 'configuration failed' in state['error']
    assert (watcher.RUNTIME / 'public-url.txt').read_text() == 'https://old.app.lhr.life'
