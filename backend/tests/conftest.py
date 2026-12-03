"""Общие приспособления для тестов."""

from __future__ import annotations

import os
import sys
from uuid import UUID
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://rental:rental@127.0.0.1:55432/rental_test",
)
MAIN_DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://rental:rental@127.0.0.1:55432/rental",
)
UUID_TEST_ORG = UUID("11111111-1111-1111-1111-111111111111")


def _database_exists(url: str) -> bool:
    """Проверяет, что база принимает соединения. Без падения при отсутствии."""
    import psycopg

    try:
        with psycopg.connect(url, connect_timeout=5) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="session")
def database_url() -> str:
    """База для тестов.

    Если отдельная тестовая база не подготовлена, тесты сообщают как её создать,
    а не падают с невнятной ошибкой пула.
    """
    if not _database_exists(TEST_DATABASE_URL):
        pytest.exit(
            "нет тестовой базы. Подготовьте её командой:\n"
            "  ./backend/scripts/prepare_test_db.sh\n"
            f"Ожидается: {TEST_DATABASE_URL}",
            returncode=1,
        )
    return TEST_DATABASE_URL


def _cleanup(execute, org: UUID) -> None:
    """Приводит тестовую базу к состоянию после сидов.

    Сиды создают только объекты, варианты, тарифы, вопросы и брони с
    источником direct. Переписок и заявок в сидах нет, поэтому всё, что
    найдено в этих таблицах оставлено тестами и удаляется целиком.
    Так прогон не зависит от прошлых запусков.
    """
    # сначала снимаем ссылки на брони, иначе удаление упрётся во внешний ключ
    execute("UPDATE rental_leads SET booking_id = NULL")
    execute("DELETE FROM rental_leads")
    execute(
        "DELETE FROM bookings WHERE organization_id = %s AND source <> 'direct'",
        (org,),
    )
    execute("DELETE FROM messages")
    execute("DELETE FROM conversations")
    execute(
        """
        DELETE FROM guests
        WHERE organization_id = %s
          AND id NOT IN (SELECT guest_id FROM bookings WHERE guest_id IS NOT NULL)
        """,
        (org,),
    )


@pytest.fixture(scope="session", autouse=True)
def pool(database_url: str):
    from app.db import close_pool, execute, init_pool

    init_pool(database_url, min_size=1, max_size=3)
    _cleanup(execute, UUID_TEST_ORG)

    yield

    # после прогона база тоже остаётся чистой
    _cleanup(execute, UUID_TEST_ORG)
    close_pool()
