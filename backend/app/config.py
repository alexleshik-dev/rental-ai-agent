"""Настройки приложения. Читаются из переменных окружения."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

DEFAULT_ORG = "11111111-1111-1111-1111-111111111111"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = _env(name).lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on", "да"}


@dataclass(frozen=True)
class LlmConfig:
    """Настройки языковой модели. Провайдер подменяется переменными."""

    base_url: str = ""
    api_key: str = ""
    model: str = ""
    timeout_seconds: int = 60
    max_tokens: int = 900
    temperature: float = 0.3

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)


@dataclass(frozen=True)
class TelegramConfig:
    token: str = ""
    enabled: bool = False
    poll_timeout: int = 25

    @property
    def configured(self) -> bool:
        return bool(self.token)


@dataclass(frozen=True)
class Settings:
    database_url: str = ""
    organization_id: UUID = field(default_factory=lambda: UUID(DEFAULT_ORG))
    app_port: int = 8080
    # 0.0.0.0 нужен, когда сервер живёт в докере: иначе проброс порта
    # из контейнера наружу не работает. На боевой машине, где спереди
    # стоит Caddy, значение сужается до 127.0.0.1 через APP_HOST.
    app_host: str = "0.0.0.0"
    llm: LlmConfig = field(default_factory=LlmConfig)
    telegram: TelegramConfig = field(default_factory=TelegramConfig)
    history_limit: int = 20
    currency: str = "RUB"
    log_level: str = "INFO"

    @staticmethod
    def from_env() -> "Settings":
        return Settings(
            database_url=_env(
                "DATABASE_URL",
                "postgresql://rental:rental@127.0.0.1:55432/rental",
            ),
            organization_id=UUID(_env("ORGANIZATION_ID", DEFAULT_ORG)),
            app_port=_env_int("APP_PORT", 8080),
            app_host=_env("APP_HOST", "0.0.0.0"),
            llm=LlmConfig(
                base_url=_env("LLM_BASE_URL"),
                api_key=_env("LLM_API_KEY"),
                model=_env("LLM_MODEL"),
                timeout_seconds=_env_int("LLM_TIMEOUT_SECONDS", 60),
                max_tokens=_env_int("LLM_MAX_TOKENS", 900),
            ),
            telegram=TelegramConfig(
                token=_env("TELEGRAM_BOT_TOKEN"),
                enabled=_env_bool("TELEGRAM_ENABLED", False),
                poll_timeout=_env_int("TELEGRAM_POLL_TIMEOUT", 25),
            ),
            history_limit=_env_int("HISTORY_LIMIT", 20),
            log_level=_env("LOG_LEVEL", "INFO").upper(),
        )


def money(minor: int | None) -> Decimal:
    """Копейки в рубли."""
    return Decimal(minor or 0) / Decimal(100)


def format_money(minor: int | None) -> str:
    """Копейки в человекочитаемую строку с разделителями.

    Разделитель разрядов и пробел перед знаком рубля неразрывные: иначе
    в узкой колонке «11 900 ₽» разрывается с переносом строки.
    """
    value = money(minor).quantize(Decimal("1"))
    whole = f"{int(value):,}".replace(",", "\u00a0")
    return f"{whole}\u00a0₽"
