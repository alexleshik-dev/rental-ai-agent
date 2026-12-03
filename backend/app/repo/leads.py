"""Заявки на бронирование и связанные брони."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from ..config import format_money
from ..db import execute, execute_returning, fetch_all, fetch_one


def create_lead(
    org: UUID,
    conversation_id: UUID | None,
    guest_id: UUID | None,
    request: dict[str, Any],
    status: str = "quoted",
) -> UUID:
    row = execute_returning(
        """
        INSERT INTO rental_leads
            (organization_id, guest_id, conversation_id, status, request)
        VALUES (%s, %s, %s, %s, %s::jsonb)
        RETURNING id
        """,
        (org, guest_id, conversation_id, status, json.dumps(request, ensure_ascii=False)),
    )
    assert row is not None
    return row["id"]


def create_booking(
    org: UUID,
    unit_id: UUID,
    guest_id: UUID | None,
    check_in: str,
    check_out: str,
    total_minor: int,
    deposit_minor: int = 0,
    source: str = "telegram",
) -> UUID:
    """Создаёт бронь в статусе «запрошена». Подтверждение и оплата вне рамок MVP."""
    row = execute_returning(
        """
        INSERT INTO bookings
            (organization_id, unit_id, guest_id, status, check_in, check_out,
             total_minor, prepaid_minor, deposit_minor, currency, source)
        VALUES (%s, %s, %s, 'requested', %s, %s, %s, 0, %s, 'RUB', %s)
        RETURNING id
        """,
        (org, unit_id, guest_id, check_in, check_out, total_minor, deposit_minor, source),
    )
    assert row is not None
    return row["id"]


def set_lead_guest(org: UUID, lead_id: UUID, guest_id: UUID) -> None:
    """Привязывает гостя к заявке, если он ещё не проставлен."""
    execute(
        """
        UPDATE rental_leads
        SET guest_id = COALESCE(guest_id, %s), updated_at = now()
        WHERE organization_id=%s AND id=%s
        """,
        (guest_id, org, lead_id),
    )


def attach_booking_to_lead(org: UUID, lead_id: UUID, booking_id: UUID,
                           status: str = "ready_to_pay") -> None:
    execute(
        """
        UPDATE rental_leads
        SET booking_id=%s, status=%s, updated_at=now()
        WHERE organization_id=%s AND id=%s
        """,
        (booking_id, status, org, lead_id),
    )


def update_lead_request(org: UUID, lead_id: UUID, request: dict[str, Any]) -> None:
    execute(
        """
        UPDATE rental_leads
        SET request=%s::jsonb, updated_at=now()
        WHERE organization_id=%s AND id=%s
        """,
        (json.dumps(request, ensure_ascii=False), org, lead_id),
    )


_LEAD_DETAIL_SELECT = """
    SELECT
        l.id, l.status, l.request, l.created_at, l.updated_at,
        l.lost_reason, l.conversation_id, l.booking_id, l.guest_id,
        COALESCE(g.display_name, 'Гость') AS guest_name,
        g.phone_normalized AS guest_phone,
        b.check_in, b.check_out, b.total_minor, b.deposit_minor,
        b.status AS booking_status,
        u.id AS unit_id, u.name AS unit_name, u.capacity AS unit_capacity,
        p.name AS property_name, p.city, p.address
    FROM rental_leads l
    LEFT JOIN guests g
      ON g.organization_id=l.organization_id AND g.id=l.guest_id
    LEFT JOIN bookings b
      ON b.organization_id=l.organization_id AND b.id=l.booking_id
    LEFT JOIN rental_units u
      ON u.organization_id=b.organization_id AND u.id=b.unit_id
    LEFT JOIN rental_properties p
      ON p.organization_id=u.organization_id AND p.id=u.property_id
"""


def _with_display(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Добавляет суммы в читаемом виде: кабинет показывает их как есть."""
    if not row:
        return row
    row["total_display"] = (
        format_money(row["total_minor"]) if row.get("total_minor") else None
    )
    row["deposit_display"] = (
        format_money(row["deposit_minor"]) if row.get("deposit_minor") else None
    )
    return row


def get_lead(org: UUID, lead_id: UUID) -> dict[str, Any] | None:
    """Заявка целиком: с гостем, объектом, броней и датами.

    Кабинет показывает карточку заявки, поэтому одной строки таблицы мало:
    нужны связанные данные, иначе поля карточки окажутся пустыми.
    """
    return _with_display(
        fetch_one(
            _LEAD_DETAIL_SELECT
            + " WHERE l.organization_id=%(org)s AND l.id=%(lead_id)s",
            {"org": org, "lead_id": lead_id},
        )
    )


def latest_lead_for_conversation(org: UUID, conversation_id: UUID) -> dict[str, Any] | None:
    """Последняя заявка переписки в том же виде, что и карточка заявки.

    Переписка показывает её прямо у себя, поэтому связанные данные нужны
    и здесь: без них блок заявки выглядит пустым.
    """
    return _with_display(
        fetch_one(
            _LEAD_DETAIL_SELECT
            + """
            WHERE l.organization_id=%(org)s AND l.conversation_id=%(conversation_id)s
            ORDER BY l.created_at DESC
            LIMIT 1
            """,
            {"org": org, "conversation_id": conversation_id},
        )
    )


def list_leads(org: UUID, limit: int = 50, offset: int = 0,
               status: str | None = None) -> list[dict[str, Any]]:
    rows = fetch_all(
        """
        SELECT
            l.id, l.status, l.request, l.created_at, l.updated_at,
            l.lost_reason,
            l.conversation_id, l.booking_id,
            COALESCE(g.display_name, 'Гость') AS guest_name,
            g.phone_normalized AS guest_phone,
            b.check_in, b.check_out, b.total_minor, b.deposit_minor, b.status AS booking_status,
            u.name AS unit_name, u.capacity AS unit_capacity,
            p.name AS property_name, p.city, p.address
        FROM rental_leads l
        LEFT JOIN guests g
          ON g.organization_id=l.organization_id AND g.id=l.guest_id
        LEFT JOIN bookings b
          ON b.organization_id=l.organization_id AND b.id=l.booking_id
        LEFT JOIN rental_units u
          ON u.organization_id=b.organization_id AND u.id=b.unit_id
        LEFT JOIN rental_properties p
          ON p.organization_id=u.organization_id AND p.id=u.property_id
        WHERE l.organization_id=%(org)s
          AND (%(status)s::text IS NULL OR l.status = %(status)s::text)
        ORDER BY l.created_at DESC
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"org": org, "status": status, "limit": limit, "offset": offset},
    )
    for r in rows:
        # ноль это отсутствие суммы, а не бесплатное проживание
        r["total_display"] = (
            format_money(r["total_minor"]) if r.get("total_minor") else None
        )
    return rows


def lead_counters(org: UUID) -> dict[str, int]:
    """Счётчики заявок по статусам для кабинета."""
    rows = fetch_all(
        "SELECT status, count(*) AS n FROM rental_leads WHERE organization_id=%s GROUP BY status",
        (org,),
    )
    out = {r["status"]: int(r["n"]) for r in rows}
    out["total"] = sum(out.values())
    return out


def stats(org: UUID) -> dict[str, Any]:
    row = fetch_one(
        """
        SELECT
            (SELECT count(*) FROM conversations WHERE organization_id=%s) AS conversations,
            (SELECT count(*) FROM messages WHERE organization_id=%s) AS messages,
            (SELECT count(*) FROM rental_leads WHERE organization_id=%s) AS leads,
            (SELECT count(*) FROM rental_leads WHERE organization_id=%s
                AND status IN ('ready_to_pay','won')) AS hot_leads
        """,
        (org, org, org, org),
    )
    return row or {}
