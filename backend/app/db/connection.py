"""Neon Postgres connection pool.

Neon scales to zero after ~5 idle minutes and drops connections, so every borrowed
connection is health-checked first. The pool opens without waiting, so the API can
start (and /api/health can report the problem) even while the database is asleep.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

_pool: ConnectionPool | None = None


class DatabaseUnavailable(Exception):
    pass


def open_pool(database_url: str) -> None:
    global _pool
    if not database_url:
        raise RuntimeError("DATABASE_URL is not set")
    _pool = ConnectionPool(
        database_url,
        min_size=1,
        max_size=4,
        open=False,
        timeout=20,          # seconds to wait for a connection (covers Neon wake-up)
        max_idle=240,        # recycle before Neon's idle cutoff
        check=ConnectionPool.check_connection,
        kwargs={
            "autocommit": True,
            "connect_timeout": 15,
            "application_name": "sal-hacham-api",
            "row_factory": dict_row,
            # Read-only API: a bug here can never modify prices.
            "options": "-c default_transaction_read_only=on -c statement_timeout=10000",
        },
    )
    _pool.open(wait=False)


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def get_conn() -> Iterator[psycopg.Connection]:
    if _pool is None:
        raise DatabaseUnavailable("pool not open")
    try:
        with _pool.connection() as conn:
            yield conn
    except (PoolTimeout, psycopg.OperationalError) as e:
        raise DatabaseUnavailable(type(e).__name__) from e
