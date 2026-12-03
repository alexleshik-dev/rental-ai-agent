"""Реестр каналов.

Как добавить новый канал (например ChatApp или агрегатор):
1. создать модуль рядом с telegram.py с классом-наследником Channel;
2. в его parse_incoming разобрать полезную нагрузку провайдера в IncomingMessage;
3. в его send_reply отправить ответ обратно в тот же диалог;
4. добавить класс в _FACTORIES ниже;
5. добавить строку в channel_accounts (или через кабинет), чтобы включить канал
   для организации.

Ядро диалога и кабинет при этом не меняются: они работают через provider
и external_conversation_id.
"""

from __future__ import annotations

import logging
from typing import Any

from .base import Channel, ChannelError, IncomingMessage
from .telegram import TelegramChannel
from .webchat import WebChatChannel

log = logging.getLogger(__name__)

_FACTORIES: dict[str, Any] = {
    "telegram": lambda cfg: TelegramChannel(
        token=cfg.get("bot_token") or "",
        api_base=cfg.get("api_base") or "https://api.telegram.org",
    ),
    "webchat": lambda cfg: WebChatChannel(),
}

SUPPORTED_PROVIDERS = tuple(_FACTORIES)


def build_channel(provider: str, config: dict[str, Any] | None = None) -> Channel:
    """Создаёт канал по имени провайдера."""
    factory = _FACTORIES.get(provider)
    if not factory:
        raise ChannelError(
            f"канал «{provider}» не поддерживается. Доступны: {', '.join(SUPPORTED_PROVIDERS)}"
        )
    return factory(config or {})


def providers_from_db(org_id: Any) -> list[dict[str, Any]]:
    """Список подключённых каналов организации с их настройками."""
    from ..repo import knowledge as kb_repo
    return kb_repo.list_channels(org_id)


def channel_for_provider(org_id: Any, provider: str) -> Channel | None:
    """Канал по провайдеру, если он подключён для организации."""
    for row in providers_from_db(org_id):
        if row.get("provider") == provider and row.get("is_active", True):
            return build_channel(
                provider,
                {
                    "bot_token": row.get("bot_token"),
                    "api_base": row.get("api_base"),
                },
            )
    return None


__all__ = [
    "Channel",
    "ChannelError",
    "IncomingMessage",
    "SUPPORTED_PROVIDERS",
    "build_channel",
    "channel_for_provider",
    "providers_from_db",
]
