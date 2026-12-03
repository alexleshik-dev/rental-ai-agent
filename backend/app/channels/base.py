"""Каналы связи. Каждый канал умеет принимать сообщения и отправлять ответы.

Чтобы добавить новый канал, достаточно:
1. написать класс-наследник Channel с методом send_reply;
2. зарегистрировать его в registry.py.

Ядро диалога про канал ничего не знает: оно получает provider и внешний id переписки.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)


@dataclass
class IncomingMessage:
    """Нормализованное входящее сообщение из любого канала."""

    provider: str
    external_conversation_id: str
    text: str
    external_message_id: str | None = None
    sender_name: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class ChannelError(RuntimeError):
    pass


class Channel:
    """Базовый канал."""

    provider: str = "base"

    def send_reply(self, external_conversation_id: str, text: str) -> bool:
        raise NotImplementedError

    def parse_incoming(self, payload: dict[str, Any]) -> IncomingMessage | None:
        """Разбирает тело запроса в нормализованное сообщение."""
        raise NotImplementedError


def _post_json(url: str, payload: dict[str, Any], timeout: int = 15) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body) if body.strip() else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ChannelError(f"HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ChannelError(f"сеть недоступна: {exc}") from exc
