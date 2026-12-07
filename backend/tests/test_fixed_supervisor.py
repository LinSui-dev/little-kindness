import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture
def fixed(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[2] / 'scripts/watch-ngrok.py'
    spec = importlib.util.spec_from_file_location('isolated_fixed_supervisor', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.real_health = module.health
    monkeypatch.setattr(module, 'RUNTIME', tmp_path)
    monkeypatch.setattr(module, 'settings', lambda: {'NGROK_DOMAIN': 'assigned.ngrok-free.dev', 'NGROK_PUBLIC_PROBES': '1'})
    monkeypatch.setattr(module, 'health', lambda *a, **kw: True)
    return module


def test_running_agent_is_never_restarted_or_rotated(fixed, monkeypatch):
    monkeypatch.setattr(fixed, 'process_matches', lambda name: True)
    monkeypatch.setattr(fixed, 'restart', lambda name: pytest.fail('A live agent handles its own reconnection'))
    state = fixed.Supervisor().inspect()
    assert state['healthy']
    assert state['publicUrl'] == 'https://assigned.ngrok-free.dev'


def test_exited_agent_is_restarted_without_changing_domain(fixed, monkeypatch):
    alive = {'public': True, 'admin': True, 'ngrok': False}
    calls = []
    monkeypatch.setattr(fixed, 'process_matches', lambda name: alive[name])
    def restart(name):
        calls.append(name)
        alive[name] = True
        return True
    monkeypatch.setattr(fixed, 'restart', restart)
    state = fixed.Supervisor().inspect()
    assert calls == ['ngrok']
    assert state['healthy'] and state['publicUrl'] == 'https://assigned.ngrok-free.dev'


def test_live_agent_with_network_outage_is_not_restarted(fixed, monkeypatch):
    monkeypatch.setattr(fixed, 'process_matches', lambda name: True)
    monkeypatch.setattr(fixed, 'health', lambda url, local=False: local)
    monkeypatch.setattr(fixed, 'restart', lambda name: pytest.fail('Do not create new sessions during transient network loss'))
    state = fixed.Supervisor().inspect()
    assert state['localHealthy'] and not state['publicReachable'] and not state['healthy']


def test_public_probes_respect_free_request_budget(fixed, monkeypatch):
    monkeypatch.setattr(fixed, 'process_matches', lambda name: True)
    probes = []
    monkeypatch.setattr(fixed, 'health', lambda url, local=False: probes.append(local) or True)
    watcher = fixed.Supervisor()
    watcher.inspect()
    watcher.inspect()
    assert probes.count(False) == 1
    assert probes.count(True) == 2


def test_default_monitor_never_consumes_public_requests(fixed, monkeypatch):
    monkeypatch.setattr(fixed, 'settings', lambda: {'NGROK_DOMAIN': 'assigned.ngrok-free.dev'})
    monkeypatch.setattr(fixed, 'process_matches', lambda name: True)
    def local_only(url, local=False):
        assert local
        return True
    monkeypatch.setattr(fixed, 'health', local_only)
    state = fixed.Supervisor().inspect()
    assert state['healthy'] and state['publicReachable'] is None
    assert not state['publicProbesEnabled']


def test_restart_failures_back_off(fixed, monkeypatch):
    calls = []
    monkeypatch.setattr(fixed, 'process_matches', lambda name: name != 'ngrok')
    monkeypatch.setattr(fixed, 'restart', lambda name: calls.append(name) or False)
    watcher = fixed.Supervisor()
    assert not watcher.inspect()['healthy']
    watcher.inspect()
    assert calls == ['ngrok']


def test_exited_backend_is_recovered_without_reset(fixed, monkeypatch):
    alive = {'public': False, 'admin': True, 'ngrok': True}
    monkeypatch.setattr(fixed, 'process_matches', lambda name: alive[name])
    monkeypatch.setattr(fixed, 'restart', lambda name: alive.__setitem__(name, True) or True)
    assert fixed.Supervisor().inspect()['healthy']


def test_unassigned_domain_is_rejected_before_network_calls(fixed, monkeypatch):
    monkeypatch.setattr(fixed, 'settings', lambda: {'NGROK_DOMAIN': 'attacker.example'})
    monkeypatch.setattr(fixed, 'health', lambda *a, **kw: pytest.fail('No unexpected network destination'))
    with pytest.raises(RuntimeError):
        fixed.Supervisor().inspect()


def test_public_probe_has_an_outer_timeout(fixed, monkeypatch):
    def blocked(command, **kwargs):
        assert kwargs['timeout'] == 16
        raise fixed.subprocess.TimeoutExpired(command, 16)
    monkeypatch.setattr(fixed.subprocess, 'run', blocked)
    assert fixed.real_health('https://assigned.ngrok-free.dev') is False


def test_public_probe_does_not_read_or_pass_account_credentials(fixed, monkeypatch):
    def probe(command, **kwargs):
        assert 'agent.yml' not in ' '.join(command)
        assert '--probe' in command
        return type('Result', (), {'returncode': 0, 'stdout': b'{"healthy": true}'})()
    monkeypatch.setattr(fixed.subprocess, 'run', probe)
    assert fixed.real_health('https://assigned.ngrok-free.dev') is True
