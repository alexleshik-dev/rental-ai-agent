"""Телеграм-канал.

Отправка идёт напрямую в Bot API через стандартную библиотеку.
Приём: либо вебхук (сервер), либо опрос getUpdates (локальный запуск).
"""

from __future__ import annotations

import logging
from typing import Any

from .base import Channel, ChannelError, IncomingMessage, _post_json

log = logging.getLogger(__name__)


class TelegramChannel(Channel):
    provider = "telegram"

    def __init__(self, token: str, api_base: str = "https://api.telegram.org") -> None:
        if not token:
            raise ValueError("не задан токен телеграм-бота")
        self.token = token
        self.api_base = api_base.rstrip("/")

    @property
    def _url(self) -> str:
        return f"{self.api_base}/bot{self.token}"

    # ------------------------------------------------------------------ приём
    def parse_incoming(self, payload: dict[str, Any]) -> IncomingMessage | None:
        """Разбирает update от Telegram."""
        msg = payload.get("message") or payload.get("edited_message")
        if not msg:
            return None
        chat = msg.get("chat") or {}
        chat_id = chat.get("id")
        text = msg.get("text")
        if chat_id is None or not text:
            return None
        sender = msg.get("from") or {}
        name = " ".join(
            p for p in [sender.get("first_name"), sender.get("last_name")] if p
        ) or sender.get("username")
        return IncomingMessage(
            provider=self.provider,
            external_conversation_id=str(chat_id),
            text=text,
            external_message_id=str(msg.get("message_id")) if msg.get("message_id") else None,
            sender_name=name,
            raw=payload,
        )

    # --------------------------------------------------------------- отправка
    def send_reply(self, external_conversation_id: str, text: str) -> bool:
        try:
            _post_json(
                f"{self._url}/sendMessage",
                {"chat_id": external_conversation_id, "text": text[:4096]},
            )
            return True
        except ChannelError as exc:
            log.error("не удалось отправить в телеграм %s: %s",
                      external_conversation_id, exc)
            return False

    # ------------------------------------------------ длинный опрос (для локали)
    def get_updates(self, offset: int | None = None, timeout: int = 25) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            payload["offset"] = offset
        data = _post_json(f"{self._url}/getUpdates", payload, timeout=timeout + 10)
        if not data.get("ok"):
            raise ChannelError(f"getUpdates: {data.get('description')}")
        return data.get("result") or []

    def set_webhook(self, url: str) -> dict[str, Any]:
        return _post_json(f"{self._url}/setWebhook", {"url": url})

    def delete_webhook(self) -> dict[str, Any]:
        return _post_json(f"{self._url}/deleteWebhook", {"drop_pending_updates": False})

    def get_me(self) -> dict[str, Any]:
        import urllib.request
        with urllib.request.urlopen(f"{self._url}/getMe", timeout=15) as resp:
            import json as _json
            data = _json.loads(resp.read().decode("utf-8"))
        if not data.get("ok"):
            raise ChannelError(f"getMe: {data.get('description')}")
        return data.get("result") or {}
