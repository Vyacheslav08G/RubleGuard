"""Private PostgreSQL backup and restore drill into a disposable database."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import secrets
import subprocess
from datetime import datetime, timezone


def sha256(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def docker(container, *args, **kwargs):
    return subprocess.run(['docker', 'exec', '-i', container, *args], check=True, **kwargs)


def private_open(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb')


def backup(container, user, database, directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = 'rubleguard-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(8) + '.dump'
    path = directory / name
    sidecar = path.with_suffix('.dump.sha256')
    with private_open(path) as f:
        try:
            docker(container, 'pg_dump', '-U', user, '-d', database, '-Fc', '--no-owner', '--no-privileges', stdout=f)
            f.flush(); os.fsync(f.fileno())
        except BaseException:
            f.close(); path.unlink(missing_ok=True); raise
    try:
        if path.stat().st_size == 0:
            raise RuntimeError('Empty backup')
        with path.open('rb') as f:
            docker(container, 'pg_restore', '--list', stdin=f, stdout=subprocess.DEVNULL)
        with private_open(sidecar) as f:
            f.write((sha256(path) + '\n').encode('ascii')); f.flush(); os.fsync(f.fileno())
    except BaseException:
        path.unlink(missing_ok=True); sidecar.unlink(missing_ok=True)
        raise
    return path


def verify(path):
    expected = path.with_suffix('.dump.sha256').read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[0-9a-f]{64}', expected) or sha256(path) != expected:
        raise RuntimeError('Backup checksum mismatch')


def restore_drill(container, user, path):
    verify(path)
    name = 'rg_restore_' + secrets.token_hex(12)
    docker(container, 'createdb', '-U', user, '--maintenance-db=postgres', name)
    try:
        with path.open('rb') as f:
            docker(container, 'pg_restore', '-U', user, '-d', name, '--no-owner', '--no-privileges', '--exit-on-error', '--single-transaction', stdin=f)
        result = docker(container, 'psql', '-U', user, '-d', name, '-At', '-v', 'ON_ERROR_STOP=1', '-c', 'SELECT count(*) FROM users; SELECT count(*) FROM deals; SELECT count(*) FROM agent_tasks; SELECT count(*) FROM schema_migrations;', stdout=subprocess.PIPE, text=True)
        counts = result.stdout.splitlines()
        if len(counts) != 4 or not all(v.isdecimal() for v in counts):
            raise RuntimeError('Restore schema check failed')
        print('Restore drill passed: users, deals, agent_tasks, schema_migrations readable.')
    finally:
        docker(container, 'dropdb', '-U', user, '--maintenance-db=postgres', name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('backup', 'verify', 'drill'))
    p.add_argument('--container', default='rubleguard-team-db-1')
    p.add_argument('--user', default='rubleguard')
    p.add_argument('--database', default='rubleguard')
    p.add_argument('--directory', type=Path, default=Path('backups'))
    p.add_argument('--file', type=Path)
    args = p.parse_args()
    if args.action == 'backup':
        print(backup(args.container, args.user, args.database, args.directory))
    elif args.file is None:
        p.error('--file is required')
    elif args.action == 'verify':
        verify(args.file); print('Checksum OK')
    else:
        restore_drill(args.container, args.user, args.file)


if __name__ == '__main__':
    main()
