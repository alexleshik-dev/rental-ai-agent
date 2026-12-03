"""Инструкция бота, база типовых вопросов, каналы.

Все запросы приведены к фактической схеме из 001_schema.sql.
Токены каналов лежат в channel_secrets и наружу не отдаются.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

from ..db import execute, execute_returning, fetch_all, fetch_one


# ---------------------------------------------------------------------------
# Настройки бота
# ---------------------------------------------------------------------------
def get_settings(org: UUID) -> dict[str, Any]:
    row = fetch_one(
        "SELECT * FROM assistant_settings WHERE organization_id=%s", (org,)
    )
    if row:
        return row
    return {
        "organization_id": org,
        "greeting": "Здравствуйте! Помогу подобрать жильё. Напишите даты и число гостей.",
        "instructions": "Ты помощник сервиса посуточной аренды. Подбирай варианты "
                        "только через инструменты, ничего не придумывай.",
        "is_active": True,
    }


def update_settings(
    org: UUID,
    instructions: str | None = None,
    greeting: str | None = None,
    is_active: bool | None = None,
    changed_by: str = "cabinet",
) -> dict[str, Any]:
    """Обновляет только переданные поля и пишет версию в историю."""
    current = get_settings(org)
    new_instructions = current.get("instructions") if instructions is None else instructions
    new_greeting = current.get("greeting") if greeting is None else greeting
    new_active = current.get("is_active", True) if is_active is None else is_active

    execute(
        """
        INSERT INTO assistant_settings
            (organization_id, greeting, instructions, is_active, updated_at)
        VALUES (%s, %s, %s, %s, now())
        ON CONFLICT (organization_id) DO UPDATE
        SET greeting=EXCLUDED.greeting,
            instructions=EXCLUDED.instructions,
            is_active=EXCLUDED.is_active,
            updated_at=now()
        """,
        (org, new_greeting, new_instructions, new_active),
    )
    execute(
        """
        INSERT INTO assistant_settings_history
            (organization_id, instructions, greeting, changed_by)
        VALUES (%s, %s, %s, %s)
        """,
        (org, new_instructions, new_greeting, changed_by),
    )
    return get_settings(org)


# Совместимость со старым именем
save_settings = update_settings


def settings_history(org: UUID, limit: int = 20) -> list[dict[str, Any]]:
    return fetch_all(
        """
        SELECT id, instructions, greeting, changed_at, changed_by
        FROM assistant_settings_history
        WHERE organization_id=%s
        ORDER BY changed_at DESC
        LIMIT %s
        """,
        (org, limit),
    )


# ---------------------------------------------------------------------------
# База типовых вопросов
# ---------------------------------------------------------------------------
def list_knowledge(org: UUID, only_active: bool = False) -> list[dict[str, Any]]:
    sql = """
        SELECT id, question, answer, published
        FROM canonical_assistant_knowledge_entries
        WHERE organization_id=%s
    """
    if only_active:
        sql += " AND published = true"
    sql += " ORDER BY question"
    return fetch_all(sql, (org,))


def search_knowledge(org: UUID, query: str, limit: int = 3) -> list[dict[str, Any]]:
    """Поиск по базе типовых вопросов. Только опубликованное.

    Клиент пишет живым языком, поэтому ищем по отдельным значимым словам
    и ранжируем по числу совпадений. Требовать все слова подряд нельзя:
    вопрос «какой залог и во сколько заезд» так ничего не найдёт.
    """
    cleaned = " ".join((query or "").split()).lower()
    if not cleaned:
        return []
    for char in "?.,!;:()\"'":
        cleaned = cleaned.replace(char, " ")
    # значимые слова: длинные берём целиком, короткие тоже нужны («курить», «залог»)
    words = [w for w in cleaned.split() if len(w) >= 4] or [
        w for w in cleaned.split() if len(w) >= 3
    ]
    if not words:
        return []

    # основа слова: «курить» и «курить» из базы дают общий корень, а «заезд» и
    # «заезда» совпадают по первым пяти буквам. Для коротких слов корень короче,
    # иначе «курить» превратится в «кури» и перестанет находить «курить»
    def root(word: str) -> str:
        if word.startswith("кур"):
            return "кур"
        if len(word) <= 5:
            return word
        return word[:-2] if word.endswith(("ть", "ся")) else word[:5]

    patterns = [f"%{r}%" for r in sorted({root(w) for w in words})]

    # именованные параметры: при позиционных легко перепутать порядок
    hits_sql = " + ".join(
        f"CASE WHEN lower(question || ' ' || answer) LIKE %(p{i})s THEN 1 ELSE 0 END"
        for i in range(len(patterns))
    )
    where_sql = " OR ".join(
        f"(lower(question) LIKE %(p{i})s OR lower(answer) LIKE %(p{i})s)"
        for i in range(len(patterns))
    )
    params: dict[str, Any] = {f"p{i}": pattern for i, pattern in enumerate(patterns)}
    params["org"] = org
    params["limit"] = limit

    return fetch_all(
        f"""
        SELECT id, question, answer, ({hits_sql}) AS hits
        FROM canonical_assistant_knowledge_entries
        WHERE organization_id = %(org)s AND published = true
          AND ({where_sql})
        ORDER BY hits DESC, length(answer)
        LIMIT %(limit)s
        """,
        params,
    )


def create_knowledge(
    org: UUID,
    question: str,
    answer: str,
    topic: str | None = None,
    is_active: bool = True,
) -> dict[str, Any]:
    """topic оставлен в сигнатуре для совместимости: в схеме такого поля нет."""
    row = execute_returning(
        """
        INSERT INTO canonical_assistant_knowledge_entries
            (organization_id, question, answer, published)
        VALUES (%s, %s, %s, %s)
        RETURNING id, question, answer, published
        """,
        (org, question, answer, is_active),
    )
    assert row is not None
    return row


def update_knowledge(
    org: UUID,
    entry_id: UUID,
    question: str | None = None,
    answer: str | None = None,
    topic: str | None = None,
    is_active: bool | None = None,
) -> dict[str, Any] | None:
    sets: list[str] = []
    params: list[Any] = []
    if question is not None:
        sets.append("question=%s")
        params.append(question)
    if answer is not None:
        sets.append("answer=%s")
        params.append(answer)
    if is_active is not None:
        sets.append("published=%s")
        params.append(is_active)
    if not sets:
        return fetch_one(
            """SELECT id, question, answer, published
               FROM canonical_assistant_knowledge_entries
               WHERE organization_id=%s AND id=%s""",
            (org, entry_id),
        )
    params.extend([org, entry_id])
    return execute_returning(
        f"""UPDATE canonical_assistant_knowledge_entries
            SET {', '.join(sets)}
            WHERE organization_id=%s AND id=%s
            RETURNING id, question, answer, published""",
        tuple(params),
    )


def delete_knowledge(org: UUID, entry_id: UUID) -> bool:
    return execute(
        "DELETE FROM canonical_assistant_knowledge_entries WHERE organization_id=%s AND id=%s",
        (org, entry_id),
    ) > 0


# ---------------------------------------------------------------------------
# Каналы
# ---------------------------------------------------------------------------
def list_channels(org: UUID) -> list[dict[str, Any]]:
    """Каналы вместе с признаком «настроен». Токен сюда не попадает."""
    return fetch_all(
        """
        SELECT
            ca.id, ca.provider, ca.external_account_id, ca.display_name,
            ca.status, ca.public_config, ca.created_at, ca.updated_at,
            (cs.bot_token IS NOT NULL) AS has_token,
            cs.api_base
        FROM channel_accounts ca
        LEFT JOIN channel_secrets cs
          ON cs.organization_id = ca.organization_id
         AND cs.channel_account_id = ca.id
        WHERE ca.organization_id=%s
        ORDER BY ca.provider
        """,
        (org,),
    )


def get_channel_config(org: UUID, provider: str) -> dict[str, Any] | None:
    """Приватная конфигурация работающего канала для отправки сообщений.

    Статусы из схемы: connected (работает), disconnected, error, disabled.
    Отправлять имеет смысл только через подключённый канал.
    """
    return fetch_one(
        """
        SELECT ca.id, ca.provider, ca.status, cs.bot_token, cs.api_base,
               ca.public_config
        FROM channel_accounts ca
        LEFT JOIN channel_secrets cs
          ON cs.organization_id = ca.organization_id
         AND cs.channel_account_id = ca.id
        WHERE ca.organization_id=%s AND ca.provider=%s
          AND ca.status = 'connected'
        ORDER BY ca.created_at
        LIMIT 1
        """,
        (org, provider),
    )


def channel_account_id(org: UUID, provider: str) -> UUID | None:
    row = fetch_one(
        """
        SELECT id FROM channel_accounts
        WHERE organization_id=%s AND provider=%s
        ORDER BY created_at LIMIT 1
        """,
        (org, provider),
    )
    return row["id"] if row else None


def create_channel(
    org: UUID,
    provider: str,
    display_name: str,
    bot_token: str | None = None,
    api_base: str | None = None,
    external_account_id: str | None = None,
    is_active: bool = True,
    public_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # схема требует внешний идентификатор: для локального веб-чата он свой
    if not external_account_id:
        external_account_id = f"{provider}-{uuid4().hex[:12]}"
    row = execute_returning(
        """
        INSERT INTO channel_accounts
            (organization_id, provider, external_account_id, display_name,
             status, public_config)
        VALUES (%s, %s, %s, %s, %s, %s::jsonb)
        RETURNING id, provider, external_account_id, display_name, status,
                  public_config, created_at, updated_at
        """,
        (
            org, provider, external_account_id, display_name,
            "connected" if is_active else "disabled",
            json.dumps(public_config or {}, ensure_ascii=False),
        ),
    )
    assert row is not None
    if bot_token or api_base:
        execute(
            """
            INSERT INTO channel_secrets
                (organization_id, channel_account_id, bot_token, api_base, updated_at)
            VALUES (%s, %s, %s, %s, now())
            ON CONFLICT (organization_id, channel_account_id) DO UPDATE
            SET bot_token=EXCLUDED.bot_token,
                api_base=EXCLUDED.api_base,
                updated_at=now()
            """,
            (org, row["id"], bot_token, api_base),
        )
    row["has_token"] = bool(bot_token)
    return row


def update_channel(
    org: UUID,
    channel_id: UUID,
    display_name: str | None = None,
    bot_token: str | None = None,
    api_base: str | None = None,
    is_active: bool | None = None,
    public_config: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    existing = fetch_one(
        "SELECT id FROM channel_accounts WHERE organization_id=%s AND id=%s",
        (org, channel_id),
    )
    if not existing:
        return None

    sets: list[str] = []
    params: list[Any] = []
    if display_name is not None:
        sets.append("display_name=%s")
        params.append(display_name)
    if is_active is not None:
        sets.append("status=%s")
        params.append("connected" if is_active else "disabled")
    if public_config is not None:
        sets.append("public_config=%s::jsonb")
        params.append(json.dumps(public_config, ensure_ascii=False))
    if sets:
        params.extend([org, channel_id])
        execute(
            f"""UPDATE channel_accounts SET {', '.join(sets)}, updated_at=now()
                WHERE organization_id=%s AND id=%s""",
            tuple(params),
        )

    if bot_token is not None or api_base is not None:
        execute(
            """
            INSERT INTO channel_secrets
                (organization_id, channel_account_id, bot_token, api_base, updated_at)
            VALUES (%s, %s, %s, %s, now())
            ON CONFLICT (organization_id, channel_account_id) DO UPDATE
            SET bot_token=COALESCE(EXCLUDED.bot_token, channel_secrets.bot_token),
                api_base=COALESCE(EXCLUDED.api_base, channel_secrets.api_base),
                updated_at=now()
            """,
            (org, channel_id, bot_token, api_base),
        )

    return fetch_one(
        """SELECT id, provider, external_account_id, display_name, status,
                  public_config, created_at, updated_at
           FROM channel_accounts WHERE organization_id=%s AND id=%s""",
        (org, channel_id),
    )


def delete_channel(org: UUID, channel_id: UUID) -> bool:
    return execute(
        "DELETE FROM channel_accounts WHERE organization_id=%s AND id=%s",
        (org, channel_id),
    ) > 0
