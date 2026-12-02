"""Real PostgreSQL pool/concurrency smoke, isolated temporary schema (CI only)."""
import concurrent.futures
import os
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from technical import accounts, db_pool, platform_extra
from ai_engine import agent_runtime as rt


def main():
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    dsn = os.environ['TEST_DATABASE_URL']
    schema = 'rg_pool_' + uuid.uuid4().hex
    with psycopg.connect(dsn) as conn:
        conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
    try:
        os.environ.pop('TEST_DATABASE_URL')
        os.environ['DATABASE_URL'] = make_conninfo(dsn, options='-c search_path=' + schema)
        os.environ['RG_DB_POOL'] = '1'
        os.environ['RG_DB_POOL_SIZE'] = '4'
        accounts.init(); platform_extra.init(); rt.init()
        uid = accounts.register({'login':'pooltest','password':'test-only-password'})['id']
        def work(i):
            with accounts.connection() as db:
                return db.execute('SELECT ? AS n', (i,)).fetchone()['n']
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as executor:
            assert list(executor.map(work, range(100))) == list(range(100))
        ident = rt.create(uid, {'kind':'delivery','amount':10000,'deadline':7,'mode':'offline'})['id']
        def claim(i):
            return rt.claim(worker_id='pool-worker-'+str(i))
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            claims = [r for r in executor.map(claim, range(4)) if r]
        assert len(claims)==1 and claims[0]['id']==ident
        print('PostgreSQL pool smoke: 100 queries; one task claimed once.')
    finally:
        db_pool.close()
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))


if __name__=='__main__':
    main()
