"""Versioned additive migrations, serialized with the existing schema lock.

Legacy CREATE IF NOT EXISTS bootstraps remain compatible with v26 databases.
Never modify an applied migration: add a new numbered entry instead.
"""
import hashlib
import json
from datetime import datetime, timezone


def migrate(db, component, migrations):
    """Apply ordered SQL statements in the caller's transaction."""
    from technical import accounts
    if isinstance(db, accounts.Postgres):
        db.execute('SELECT pg_advisory_xact_lock(820001)')
    elif not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    db.execute('''CREATE TABLE IF NOT EXISTS schema_migrations (
        component TEXT NOT NULL, version INTEGER NOT NULL,
        checksum TEXT NOT NULL, applied_at TEXT NOT NULL,
        PRIMARY KEY(component,version))''')
    versions = [version for version, _ in migrations]
    if versions != list(range(1, len(versions) + 1)):
        raise RuntimeError('Non-contiguous schema migrations')
    existing = {r['version']: r['checksum'] for r in db.execute(
        'SELECT version,checksum FROM schema_migrations WHERE component=?', (component,))}
    if sorted(existing) != list(range(1,len(existing)+1)):
        raise RuntimeError('Database migration history has a gap')
    if set(existing) - set(versions):
        raise RuntimeError('Database schema is newer than this application')
    for version, statements in migrations:
        checksum = hashlib.sha256(json.dumps(statements, ensure_ascii=True).encode()).hexdigest()
        if version in existing:
            if existing[version] != checksum:
                raise RuntimeError('Applied migration checksum mismatch')
            continue
        for statement in statements:
            db.execute(statement)
        db.execute('INSERT INTO schema_migrations VALUES(?,?,?,?)',
                   (component,version,checksum,datetime.now(timezone.utc).isoformat()))


ACCOUNTS = ((1, (
    'CREATE INDEX IF NOT EXISTS deals_owner_order ON deals(user_id,updated_at DESC,id)',
    'CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires)',
    'CREATE INDEX IF NOT EXISTS login_attempts_cleanup ON login_attempts(created)',
)),(2, (
    'CREATE TABLE IF NOT EXISTS registration_challenges (id TEXT PRIMARY KEY, login TEXT NOT NULL, email TEXT NOT NULL, name TEXT NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL, code_hash TEXT NOT NULL, created BIGINT NOT NULL, expires BIGINT NOT NULL, attempts INTEGER NOT NULL)',
    'CREATE INDEX IF NOT EXISTS registration_expiry ON registration_challenges(expires)',
    'CREATE INDEX IF NOT EXISTS registration_email ON registration_challenges(email,created)',
    'CREATE INDEX IF NOT EXISTS registration_login ON registration_challenges(login,created)',
    'CREATE TABLE IF NOT EXISTS verified_emails (user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, email TEXT NOT NULL UNIQUE, verified_at TEXT NOT NULL)',
)),(3, (
    'ALTER TABLE users ADD COLUMN is_guest INTEGER NOT NULL DEFAULT 0',
    "UPDATE users SET is_guest=1 WHERE password_hash LIKE 'guest-locked:%'",
)))
ACTIVITY = ((1, (
    'CREATE INDEX IF NOT EXISTS activity_owner_order ON activity(user_id,id DESC)',
)),)
AGENT = ((1, (
    'CREATE INDEX IF NOT EXISTS agent_tasks_owner_order ON agent_tasks(user_id,updated_at DESC,id DESC)',
    'CREATE INDEX IF NOT EXISTS worker_heartbeat_seen ON worker_heartbeat(seen_at)',
    'CREATE INDEX IF NOT EXISTS watch_ai_budget ON watch_records(user_id,outcome,created)',
)),)
