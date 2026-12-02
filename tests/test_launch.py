import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import launch
from ai_engine.orchestration import call


def test_platform_paths(tmp_path):
    assert launch.venv_python(tmp_path, True) == tmp_path / '.venv/Scripts/python.exe'
    assert launch.venv_python(tmp_path, False) == tmp_path / '.venv/bin/python'


def test_percent_encoded_password():
    assert launch.database_url('a:b@c/% #') == 'postgresql://rubleguard:a%3Ab%40c%2F%25%20%23@127.0.0.1:5433/rubleguard'


def test_external_db_skips_docker():
    env = {'DATABASE_URL': 'postgresql://existing'}
    with patch('launch.run') as run, patch('launch.shutil.which') as which:
        launch.prepare_database(env)
    run.assert_not_called()
    which.assert_not_called()


def test_compose_uses_environment_not_command_line():
    env = {'POSTGRES_PASSWORD': 'test-only@password'}
    with patch('launch.run') as run, patch('launch.shutil.which', return_value='docker'):
        launch.prepare_database(env)
    assert run.call_count == 3
    assert run.call_args.args[0][-4:] == ['compose.local.yaml', 'up', '-d', '--wait']
    assert all('test-only' not in str(c.args[0]) for c in run.call_args_list)
    assert env['DATABASE_URL'] == launch.database_url(env['POSTGRES_PASSWORD'])


def test_check_only(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'postgresql://existing')
    with patch('launch.prepare_python', return_value=Path('python')), patch('launch.run') as run:
        assert launch.main(['--check']) == 0
        assert run.call_count == 1
        assert run.call_args.args[0][1:] == ['check_integrations.py', '--database']


def test_start_worker_count_and_loopback(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'postgresql://existing')
    monkeypatch.setenv('RG_PUBLIC_ORIGIN', 'https://example.org')
    with patch('launch.prepare_python', return_value=Path('python')), patch('launch.run') as run:
        assert launch.main(['--workers', '3']) == 0
    assert run.call_args.args[0][1:] == ['run_local.py', '--workers', 3]
    env = run.call_args.args[1]
    assert env['RG_BIND'] == '127.0.0.1' and 'RG_PUBLIC_ORIGIN' not in env
    assert env['PYTHONUTF8'] == '1'


def test_mcp_utf8_even_with_legacy_parent_environment(monkeypatch):
    monkeypatch.setenv('PYTHONIOENCODING', 'cp1252')
    # Real subprocess; the knowledge tool returns Russian text.
    from ai_engine.labtools import TOOLS
    assert 'search_knowledge' in TOOLS
    result = call('search_knowledge', {'query': 'цифровой рубль'})
    assert result is not None
