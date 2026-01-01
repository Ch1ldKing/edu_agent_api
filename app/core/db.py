import os
from contextlib import contextmanager
from typing import Iterator

from psycopg_pool import ConnectionPool

_pool: ConnectionPool | None = None


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        db_uri = os.getenv("DATABASE_URI")
        if not db_uri:
            raise ValueError("DATABASE_URI is not set")
        _pool = ConnectionPool(conninfo=db_uri)
    return _pool


@contextmanager
def get_conn() -> Iterator:
    pool = get_pool()
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)
