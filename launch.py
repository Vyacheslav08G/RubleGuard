"""Portable local setup: Windows, Linux and macOS. No secrets written to Git."""
import argparse
import getpass
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent


def venv_python(root=ROOT, windows=None):
    if windows is None:
        windows = os.name == 'nt'
    return root / '.venv' / ('Scripts/python.exe' if windows else 'bin/python')


def database_url(password):
    return 'postgresql://rubleguard:' + quote(password, safe='') + '@127.0.0.1:5433/rubleguard'


def run(command, env):
    subprocess.run([str(x) for x in command], cwd=ROOT, env=env, check=True)


def prepare_python(env):
    python = venv_python()
    if not python.is_file():
        print('Creating .venv...', flush=True)
        venv.EnvBuilder(with_pip=True).create(ROOT / '.venv')
    fingerprint = hashlib.sha256((ROOT / 'requirements.txt').read_bytes()).hexdigest()
    stamp = ROOT / '.venv' / '.rubleguard-dependencies'
    if not stamp.exists() or stamp.read_text(encoding='ascii') != fingerprint:
        print('Installing Python dependencies...', flush=True)
        run([python, '-m', 'pip', 'install', '-r', 'requirements.txt'], env)
        stamp.write_text(fingerprint, encoding='ascii')
    return python


def prepare_database(env):
    if env.get('DATABASE_URL'):
        print('Using configured PostgreSQL DATABASE_URL (not displayed).', flush=True)
        return
    docker = shutil.which('docker')
    if not docker:
        raise RuntimeError('Install Docker with Compose v2, or set DATABASE_URL for an existing PostgreSQL server.')
    run([docker, 'compose', 'version'], env)
    run([docker, 'info', '--format', '{{.ServerVersion}}'], env)
    password = env.get('POSTGRES_PASSWORD') or getpass.getpass('PostgreSQL password (new database: choose one; existing database: reuse it): ')
    if not password or '\n' in password or '\r' in password:
        raise RuntimeError('A non-empty, single-line PostgreSQL password is required.')
    env['POSTGRES_PASSWORD'] = password
    env['DATABASE_URL'] = database_url(password)
    run([docker, 'compose', '-f', 'compose.local.yaml', 'up', '-d', '--wait'], env)


def run_demo(env, workers, check):
    for name in ('DATABASE_URL', 'GIGACHAT_CREDENTIALS', 'GIGACHAT_ACCESS_TOKEN'):
        env.pop(name, None)
    env['RG_NO_DEMO_WORKER'] = '1'
    with tempfile.TemporaryDirectory(prefix='rubleguard-demo-') as directory:
        env['RG_DEMO_DB'] = str(Path(directory) / 'demo.sqlite3')
        if check:
            from technical import accounts, platform_extra
            from ai_engine import agent_runtime
            previous = accounts.DB
            try:
                accounts.DB = Path(env['RG_DEMO_DB'])
                accounts.init()
                platform_extra.init()
                agent_runtime.init()
            finally:
                accounts.DB = previous
            print('SQLite demo ready. Temporary accounts and deals last until you stop the demo.', flush=True)
            return 0
        python = prepare_python(env)
        run([python, '-c', 'from technical import accounts, platform_extra; from ai_engine import agent_runtime; accounts.init(); platform_extra.init(); agent_runtime.init()'], env)
        print('SQLite demo ready. Temporary accounts and deals last until you stop the demo.', flush=True)
        print(f"Open http://127.0.0.1:{env['PORT']}/ to start.", flush=True)
        run([python, 'run_local.py', '--workers', workers], env)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=2)
    parser.add_argument('--gigachat', action='store_true', help='Prompt for GigaChat Authorization Key if not already set.')
    parser.add_argument('--check', action='store_true', help='Prepare and verify integrations without starting the website.')
    parser.add_argument('--demo', action='store_true', help='Temporary local SQLite demo, no Docker or GigaChat key.')
    args = parser.parse_args(argv)
    if args.demo and args.gigachat:
        parser.error('--demo uses the offline planner. Use --gigachat for the PostgreSQL launch.')
    if sys.version_info < (3, 11):
        parser.error('Python 3.11+ required; Python 3.12 recommended.')
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    # Local launcher deliberately binds to loopback; public deployment uses compose.yaml.
    env['RG_BIND'] = '127.0.0.1'
    env.pop('RG_PUBLIC_ORIGIN', None)
    try:
        port = int(env.get('PORT', '8250'))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        parser.error('PORT must be an integer from 1 to 65535.')
    env['PORT'] = str(port)
    try:
        if args.demo:
            return run_demo(env, args.workers, args.check)
        env.pop('RG_DEMO_DB', None)
        python = prepare_python(env)
        prepare_database(env)
        run([python, 'check_integrations.py', '--database'], env)
        if args.gigachat:
            if not env.get('GIGACHAT_CREDENTIALS'):
                env['GIGACHAT_CREDENTIALS'] = getpass.getpass('GigaChat Authorization Key: ')
            if not env['GIGACHAT_CREDENTIALS']:
                raise RuntimeError('GigaChat Authorization Key must not be empty.')
            env.setdefault('GIGACHAT_SCOPE', 'GIGACHAT_API_PERS')
            env.setdefault('GIGACHAT_MODEL', 'GigaChat-3-Lightning')
            run([python, 'check_integrations.py', '--gigachat', '--agent'], env)
        if args.check:
            print('Integration checks passed.', flush=True)
            return 0
        print(f'Open http://127.0.0.1:{port}/ after the server starts. Stop with Ctrl+C.', flush=True)
        run([python, 'run_local.py', '--workers', args.workers], env)
    except KeyboardInterrupt:
        print('\nStopped.' if args.demo else '\nStopped. PostgreSQL data is preserved.')
        return 0
    except subprocess.CalledProcessError as exc:
        print(f'Launch step failed (exit {exc.returncode}). Check the preceding output; existing databases keep their original password. Do not delete database volumes.', file=sys.stderr)
        return 1
    except (RuntimeError, OSError) as exc:
        print(f'Launch failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
