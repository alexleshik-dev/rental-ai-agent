"""Переписки, гости и сообщения."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from ..db import execute_returning, fetch_all, fetch_one
from ..models import Conversation, Guest, Message
from ..text import humanize


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def get_or_create_guest(org: UUID, display_name: str = "",
                        phone: str | None = None, email: str | None = None) -> UUID:
    """Находит гостя по телефону или почте, иначе создаёт нового."""
    existing = None
    if phone:
        existing = fetch_one(
            "SELECT id FROM guests WHERE organization_id=%s AND phone_normalized=%s",
            (org, phone),
        )
    if existing is None and email:
        existing = fetch_one(
            "SELECT id FROM guests WHERE organization_id=%s AND email_normalized=%s",
            (org, email),
        )
    if existing:
        return existing["id"]

    row = execute_returning(
        """
        INSERT INTO guests (organization_id, display_name, phone_normalized, email_normalized)
        VALUES (%s, %s, %s, %s)
        RETURNING id
        """,
        (org, display_name, phone, email),
    )
    assert row is not None
    return row["id"]


def get_or_create_conversation(
    org: UUID,
    channel_account_id: UUID | None,
    provider: str,
    external_conversation_id: str,
    guest_id: UUID | None = None,
) -> UUID:
    """Возвращает переписку по внешнему идентификатору канала."""
    row = fetch_one(
        """
        SELECT id FROM conversations
        WHERE organization_id=%s
          AND provider=%s
          AND external_conversation_id=%s
          AND channel_account_id IS NOT DISTINCT FROM %s
        """,
        (org, provider, external_conversation_id, channel_account_id),
    )
    if row:
        return row["id"]

    created = execute_returning(
        """
        INSERT INTO conversations
            (organization_id, guest_id, channel_account_id, provider, transport,
             external_conversation_id, status)
        VALUES (%s, %s, %s, %s, %s, %s, 'open')
        RETURNING id
        """,
        (org, guest_id, channel_account_id, provider, provider, external_conversation_id),
    )
    assert created is not None
    return created["id"]


def load_conversation(org: UUID, conversation_id: UUID) -> Conversation | None:
    row = fetch_one(
        """
        SELECT c.*, g.display_name AS guest_name, g.phone_normalized, g.email_normalized
        FROM conversations c
        LEFT JOIN guests g
          ON g.organization_id = c.organization_id AND g.id = c.guest_id
        WHERE c.organization_id = %s AND c.id = %s
        """,
        (org, conversation_id),
    )
    if not row:
        return None
    guest = None
    if row["guest_id"]:
        guest = Guest(
            id=row["guest_id"],
            display_name=row["guest_name"] or "",
            phone_normalized=row["phone_normalized"],
            email_normalized=row["email_normalized"],
        )
    return Conversation(
        id=row["id"],
        organization_id=row["organization_id"],
        channel_account_id=row["channel_account_id"],
        provider=row["provider"] or "",
        external_conversation_id=row["external_conversation_id"],
        guest_id=row["guest_id"],
        status=row["status"],
        guest=guest,
    )


def save_message(
    org: UUID,
    conversation_id: UUID,
    direction: str,
    body: str,
    external_message_id: str | None = None,
    delivery_status: str | None = None,
) -> UUID:
    if delivery_status is None:
        delivery_status = "received" if direction == "inbound" else "sent"
    row = execute_returning(
        """
        INSERT INTO messages
            (organization_id, conversation_id, external_message_id, direction,
             delivery_status, body, sent_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (org, conversation_id, external_message_id, direction,
         delivery_status, body, _utcnow()),
    )
    assert row is not None
    return row["id"]


def is_duplicate_inbound(org: UUID, conversation_id: UUID,
                         external_message_id: str | None) -> bool:
    """Защита от повторной обработки одного и того же входящего."""
    if not external_message_id:
        return False
    row = fetch_one(
        """
        SELECT 1 AS x FROM messages
        WHERE organization_id=%s AND conversation_id=%s
          AND external_message_id=%s AND direction='inbound'
        LIMIT 1
        """,
        (org, conversation_id, external_message_id),
    )
    return row is not None


def history(org: UUID, conversation_id: UUID, limit: int = 20) -> list[Message]:
    rows = fetch_all(
        """
        SELECT id, direction, body, sent_at, delivery_status
        FROM messages
        WHERE organization_id=%s AND conversation_id=%s
        ORDER BY sent_at DESC, id DESC
        LIMIT %s
        """,
        (org, conversation_id, limit),
    )
    out = [
        Message(
            id=r["id"], direction=r["direction"], body=r["body"],
            sent_at=r["sent_at"], delivery_status=r["delivery_status"],
        )
        for r in reversed(rows)
    ]
    return out


def set_conversation_status(org: UUID, conversation_id: UUID, status: str) -> None:
    from ..db import execute
    execute(
        "UPDATE conversations SET status=%s, updated_at=now() WHERE organization_id=%s AND id=%s",
        (status, org, conversation_id),
    )


def list_conversations(org: UUID, limit: int = 50, offset: int = 0,
                       provider: str | None = None) -> list[dict[str, Any]]:
    rows = fetch_all(
        """
        SELECT
            c.id, c.provider, c.status, c.external_conversation_id,
            c.created_at, c.updated_at,
            COALESCE(g.display_name, 'Гость') AS guest_name,
            ca.display_name AS channel_name,
            (SELECT m.body FROM messages m
              WHERE m.organization_id=c.organization_id AND m.conversation_id=c.id
              ORDER BY m.sent_at DESC, m.id DESC LIMIT 1) AS last_message,
            (SELECT count(*) FROM messages m
              WHERE m.organization_id=c.organization_id AND m.conversation_id=c.id) AS message_count,
            (SELECT l.id FROM rental_leads l
              WHERE l.organization_id=c.organization_id AND l.conversation_id=c.id
              ORDER BY l.created_at DESC LIMIT 1) AS lead_id,
            (SELECT l.status FROM rental_leads l
              WHERE l.organization_id=c.organization_id AND l.conversation_id=c.id
              ORDER BY l.created_at DESC LIMIT 1) AS lead_status
        FROM conversations c
        LEFT JOIN guests g
          ON g.organization_id=c.organization_id AND g.id=c.guest_id
        LEFT JOIN channel_accounts ca
          ON ca.organization_id=c.organization_id AND ca.id=c.channel_account_id
        WHERE c.organization_id=%(org)s
          AND (%(provider)s::text IS NULL OR c.provider = %(provider)s::text)
        ORDER BY c.updated_at DESC
        LIMIT %(limit)s OFFSET %(offset)s
        """,
        {"org": org, "provider": provider, "limit": limit, "offset": offset},
    )
    # превью последнего сообщения показывается в списках: чистим разметку
    for row in rows:
        if row.get("last_message"):
            row["last_message"] = humanize(row["last_message"])
    return rows


def count_conversations(org: UUID, provider: str | None = None) -> int:
    row = fetch_one(
        """
        SELECT count(*) AS n FROM conversations
        WHERE organization_id=%s
          AND (%s::text IS NULL OR provider = %s::text)
        """,
        (org, provider, provider),
    )
    return int(row["n"]) if row else 0


def find_conversation(org: UUID, provider: str,
                      external_conversation_id: str) -> dict[str, Any] | None:
    return fetch_one(
        """
        SELECT id, provider, status, external_conversation_id, created_at, updated_at
        FROM conversations
        WHERE organization_id=%s AND provider=%s AND external_conversation_id=%s
        ORDER BY updated_at DESC
        LIMIT 1
        """,
        (org, provider, external_conversation_id),
    )


def get_conversation(org: UUID, conversation_id: UUID) -> dict[str, Any] | None:
    return fetch_one(
        """
        SELECT
            c.id, c.provider, c.status, c.external_conversation_id,
            c.created_at, c.updated_at,
            COALESCE(g.display_name, 'Гость') AS guest_name,
            g.phone_normalized AS guest_phone,
            ca.display_name AS channel_name
        FROM conversations c
        LEFT JOIN guests g
          ON g.organization_id=c.organization_id AND g.id=c.guest_id
        LEFT JOIN channel_accounts ca
          ON ca.organization_id=c.organization_id AND ca.id=c.channel_account_id
        WHERE c.organization_id=%s AND c.id=%s
        """,
        (org, conversation_id),
    )


def set_message_status(org: UUID, message_id: UUID, status: str) -> None:
    from ..db import execute
    execute(
        "UPDATE messages SET delivery_status=%s WHERE organization_id=%s AND id=%s",
        (status, org, message_id),
    )


def count_messages(org: UUID, direction: str) -> int:
    row = fetch_one(
        "SELECT count(*) AS n FROM messages WHERE organization_id=%s AND direction=%s",
        (org, direction),
    )
    return int(row["n"]) if row else 0


def count_unanswered(org: UUID) -> int:
    """Переписки, где последнее сообщение от клиента и ответа после него нет."""
    row = fetch_one(
        """
        SELECT count(*) AS n FROM (
            SELECT c.id,
                   (SELECT m.direction FROM messages m
                     WHERE m.organization_id=c.organization_id AND m.conversation_id=c.id
                     ORDER BY m.sent_at DESC, m.id DESC LIMIT 1) AS last_direction
            FROM conversations c
            WHERE c.organization_id=%s
        ) t
        WHERE t.last_direction = 'inbound'
        """,
        (org,),
    )
    return int(row["n"]) if row else 0


def mark_conversation_updated(org: UUID, conversation_id: UUID) -> None:
    from ..db import execute
    execute(
        "UPDATE conversations SET updated_at=now() WHERE organization_id=%s AND id=%s",
        (org, conversation_id),
    )
