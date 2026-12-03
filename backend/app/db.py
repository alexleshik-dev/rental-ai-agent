"""Подключение к PostgreSQL через psycopg 3 с пулом соединений."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)

Params = Mapping[Any, Any] | Sequence[Any] | None

_pool: ConnectionPool | None = None


def init_pool(database_url: str, min_size: int = 1, max_size: int = 6) -> ConnectionPool:
    """Создаёт пул. Вызывается один раз при старте приложения."""
    global _pool
    if _pool is not None:
        return _pool
    pool = ConnectionPool(
        conninfo=database_url,
        min_size=min_size,
        max_size=max_size,
        kwargs={"row_factory": dict_row, "autocommit": False},
        open=True,
    )
    # ждём готовности базы, чтобы старт не падал при поднятии контейнеров
    pool.wait(timeout=30)
    _pool = pool
    log.info("пул соединений готов")
    return pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def get_pool() -> ConnectionPool:
    if _pool is None:
        raise RuntimeError("пул не инициализирован, вызови init_pool()")
    return _pool


@contextmanager
def cursor(commit: bool = False) -> Iterator[psycopg.Cursor]:
    """Курсор с автоматическим коммитом при успехе."""
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            try:
                yield cur
                if commit:
                    conn.commit()
            except Exception:
                conn.rollback()
                raise


def fetch_all(sql: str, params: Params = None) -> list[dict[str, Any]]:
    with cursor() as cur:
        cur.execute(sql, params or ())
        return list(cur.fetchall())


def fetch_one(sql: str, params: Params = None) -> dict[str, Any] | None:
    with cursor() as cur:
        cur.execute(sql, params or ())
        return cur.fetchone()


def fetch_value(sql: str, params: Params = None) -> Any:
    with cursor() as cur:
        cur.execute(sql, params or ())
        row = cur.fetchone()
        if row is None:
            return None
        return next(iter(row.values()))


def execute(sql: str, params: Params = None) -> int:
    """Выполняет запрос на изменение. Возвращает число затронутых строк."""
    with cursor(commit=True) as cur:
        cur.execute(sql, params or ())
        return cur.rowcount


def execute_returning(sql: str, params: Params = None) -> dict[str, Any] | None:
    with cursor(commit=True) as cur:
        cur.execute(sql, params or ())
        return cur.fetchone()
