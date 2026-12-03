"""Клиент языковой модели. Провайдер задаётся переменными окружения.

Работает с любым OpenAI-совместимым API: /chat/completions.
Транспорт — стандартная библиотека (urllib), без внешних HTTP-клиентов.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from ..config import LlmConfig

log = logging.getLogger(__name__)


class LlmError(RuntimeError):
    """Ошибка обращения к модели."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class LlmReply:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = ""
    usage: dict[str, Any] = field(default_factory=dict)


class LlmClient:
    def __init__(self, config: LlmConfig) -> None:
        self.config = config

    @property
    def available(self) -> bool:
        return self.config.configured

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto",
    ) -> LlmReply:
        if not self.available:
            raise LlmError(
                "модель не настроена: заполните LLM_BASE_URL, LLM_API_KEY, LLM_MODEL"
            )

        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice

        url = self.config.base_url.rstrip("/") + "/chat/completions"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:400]
            raise LlmError(f"модель вернула {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise LlmError(f"не удалось связаться с моделью: {exc.reason}") from exc
        except TimeoutError as exc:
            raise LlmError("модель не ответила вовремя") from exc

        return self._parse(raw)

    @staticmethod
    def _parse(raw: str) -> LlmReply:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LlmError(f"ответ модели не разобрать: {raw[:200]}") from exc

        if "error" in data and not data.get("choices"):
            msg = data["error"].get("message") if isinstance(data["error"], dict) else data["error"]
            raise LlmError(f"модель вернула ошибку: {msg}")

        choices = data.get("choices") or []
        if not choices:
            raise LlmError(f"пустой ответ модели: {raw[:200]}")

        choice = choices[0]
        message = choice.get("message") or {}

        calls: list[ToolCall] = []
        for raw_call in message.get("tool_calls") or []:
            fn = raw_call.get("function") or {}
            calls.append(ToolCall(
                id=raw_call.get("id") or f"call_{len(calls)}",
                name=fn.get("name") or "",
                arguments=fn.get("arguments") or "{}",
            ))

        return LlmReply(
            content=(message.get("content") or "").strip(),
            tool_calls=calls,
            finish_reason=choice.get("finish_reason") or "",
            usage=data.get("usage") or {},
        )


def parse_arguments(raw: str) -> dict[str, Any]:
    """Разбирает аргументы вызова инструмента. Пустая строка = пустой объект."""
    text = (raw or "").strip()
    if not text:
        return {}
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        # модель иногда добавляет обрамление, пробуем вытащить объект
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            try:
                value = json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                return {}
        else:
            return {}
    return value if isinstance(value, dict) else {}
