"""Database maintenance and migration regressions; PostgreSQL variants run in CI."""
import sqlite3
import pytest
from technical import accounts, db_schema, db_pool, platform_extra
from ai_engine import agent_runtime as rt
from scripts import database_backup as backup
from test_accounts import backend, person, client


def test_migrations_preserve_data_and_are_idempotent(backend):
    a = client(backend)
    assert a('/api/account/register', person('migration27'))[0] == 201
    accounts.init(); platform_extra.init(); rt.init()
    with accounts.connection() as db:
        assert db.execute('SELECT count(*) AS n FROM users').fetchone()['n'] == 1
        assert {r['component'] for r in db.execute('SELECT component FROM schema_migrations')} == {'accounts','activity','agent'}
        expected={(component,version) for component,migrations in (('accounts',db_schema.ACCOUNTS),('activity',db_schema.ACTIVITY),('agent',db_schema.AGENT)) for version,_ in migrations}
        assert {(r['component'],r['version']) for r in db.execute('SELECT component,version FROM schema_migrations')} == expected


def test_migration_checksum_and_rollback(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, 'DB', tmp_path/'migration.sqlite3')
    accounts.init()
    with pytest.raises(RuntimeError, match='checksum'):
        with accounts.connection() as db:
            db_schema.migrate(db, 'accounts', ((1, ('SELECT 1',)),)+db_schema.ACCOUNTS[1:])
    with pytest.raises(sqlite3.Error):
        with accounts.connection() as db:
            db_schema.migrate(db, 'test', ((1, ('CREATE TABLE transient(id INTEGER)', 'INVALID SQL')),))
    with accounts.connection() as db:
        assert db.execute("SELECT count(*) AS n FROM sqlite_master WHERE name='transient'").fetchone()['n'] == 0
        assert db.execute("SELECT count(*) AS n FROM schema_migrations WHERE component='test'").fetchone()['n'] == 0


def test_backup_checksum_and_tamper(tmp_path, monkeypatch):
    def fake_docker(container, *args, **kwargs):
        if args[0]=='pg_dump': kwargs['stdout'].write(b'archive-data')
        elif args[0]=='pg_restore': assert kwargs['stdin'].read()==b'archive-data'
    monkeypatch.setattr(backup, 'docker', fake_docker)
    path=backup.backup('test','user','database',tmp_path)
    backup.verify(path)
    path.write_bytes(b'tampered')
    with pytest.raises(RuntimeError, match='checksum'):backup.verify(path)


def test_failed_backup_leaves_no_partial_file(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        kwargs['stdout'].write(b'partial'); raise RuntimeError('failure')
    monkeypatch.setattr(backup,'docker',fail)
    with pytest.raises(RuntimeError):backup.backup('test','user','database',tmp_path)
    assert list(tmp_path.iterdir())==[]


def test_pool_disabled_in_test_environment(monkeypatch):
    monkeypatch.setenv('TEST_DATABASE_URL','test-only')
    assert not db_pool.enabled()
    monkeypatch.delenv('TEST_DATABASE_URL')
    monkeypatch.setenv('RG_DB_POOL','0')
    assert not db_pool.enabled()


def test_save_checks_lease_after_lock(backend, monkeypatch):
    import json
    uid=accounts.register(person('fenced27'))['id']
    rt.create(uid, dict(kind='delivery',amount=10000,deadline=7,mode='offline'))
    now=rt.stamp(); row=rt.claim(now)
    monkeypatch.setattr(rt,'stamp',lambda:now)
    original=accounts.lock
    def delayed(db,table):
        original(db,table)
        monkeypatch.setattr(rt,'stamp',lambda:now+rt.LEASE+1)
    monkeypatch.setattr(accounts,'lock',delayed)
    assert not rt.save(row,json.loads(row['payload']),'ready')


def test_planning_context_is_bounded_and_excludes_secrets():
    from ai_engine.planner import planning_context
    ctx=planning_context({'candidate':None,'monitor':{'source_key_hash':'secret'},'interview':{'messages':['private']},'steps':[{'tool':'critic','observation':'x'*10000}]*12})
    assert ctx['step_count']==12 and len(ctx['steps'])==6
    assert all(len(s['observation'])<=2401 for s in ctx['steps'])
    assert 'monitor' not in ctx and 'interview' not in ctx
