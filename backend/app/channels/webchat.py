"""Веб-чат: канал для локальной демонстрации и тестов.

Ответ не отправляется наружу: он забирается из очереди исходящих сообщений.
Это тот же путь, что и у настоящего канала, поэтому демонстрация честная.
"""

from __future__ import annotations

from typing import Any

from .base import Channel, IncomingMessage


class WebChatChannel(Channel):
    provider = "webchat"

    def parse_incoming(self, payload: dict[str, Any]) -> IncomingMessage | None:
        text = (payload.get("text") or "").strip()
        if not text:
            return None
        chat_id = str(payload.get("conversation_id") or payload.get("chat_id") or "demo")
        return IncomingMessage(
            provider=self.provider,
            external_conversation_id=chat_id,
            text=text,
            external_message_id=str(payload.get("message_id")) if payload.get("message_id") else None,
            sender_name=payload.get("sender_name"),
            raw=payload,
        )

    def send_reply(self, external_conversation_id: str, text: str) -> bool:
        """Ответ уже сохранён в базе как outbound.

        Здесь ничего не отправляем: кабинет читает сообщения из базы.
        Метод есть, чтобы канал был полностью совместим с остальными.
        """
        return True
