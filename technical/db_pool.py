"""Bounded, process-local PostgreSQL connections; no connection crosses processes."""
import atexit
import os
import threading

try:
    from psycopg_pool import ConnectionPool, PoolTimeout, TooManyRequests
except ImportError:
    ConnectionPool = None
    class PoolTimeout(Exception): pass
    class TooManyRequests(Exception): pass

_lock = threading.Lock()
_pool = None
_dsn = None


def close():
    global _pool, _dsn
    with _lock:
        if _pool is not None:
            _pool.close()
        _pool = _dsn = None


atexit.register(close)


def enabled():
    # Tests use unique search_path DSNs; avoid retaining those connections.
    return not os.getenv('TEST_DATABASE_URL') and os.getenv('RG_DB_POOL', '1') != '0'


def get(dsn, row_factory):
    global _pool, _dsn
    if ConnectionPool is None:
        raise RuntimeError('Install psycopg pool: pip install -r requirements.txt')
    with _lock:
        if _pool is not None and _dsn != dsn:
            raise RuntimeError('Changing DATABASE_URL requires process restart')
        if _pool is None:
            size = int(os.getenv('RG_DB_POOL_SIZE', '6'))
            if not 2 <= size <= 16:
                raise RuntimeError('RG_DB_POOL_SIZE must be 2–16')
            _pool = ConnectionPool(conninfo=dsn, kwargs={'row_factory': row_factory, 'connect_timeout': 5},
                                   min_size=0, max_size=size, timeout=5, max_waiting=32,
                                   max_idle=120, check=ConnectionPool.check_connection, open=True)
            _dsn = dsn
        return _pool
