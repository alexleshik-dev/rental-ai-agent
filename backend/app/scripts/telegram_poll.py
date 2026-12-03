"""Локальный запуск Telegram-бота длинным опросом.

Нужен для демонстрации без публичного адреса: вебхук требует HTTPS,
а длинный опрос работает где угодно.

Запуск:
    python -m app.scripts.telegram_poll

Токен берётся из channel_secrets (канал telegram в кабинете) или из TELEGRAM_BOT_TOKEN.
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from datetime import date

from ..channels import channel_for_provider
from ..config import Settings
from ..db import close_pool, init_pool
from ..llm import LlmClient
from ..repo import conversations as conv_repo
from ..repo import knowledge as kb_repo
from ..agent import handle_incoming

log = logging.getLogger("telegram-poll")

_running = True


def _stop(signum, frame):  # noqa: ANN001, ARG001
    global _running
    _running = False
    log.info("останавливаюсь по сигналу %s", signum)


def main() -> int:
    settings = Settings.from_env()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    init_pool(settings.database_url)
    org = settings.organization_id

    channel = channel_for_provider(org, "telegram")
    if channel is None:
        log.error(
            "канал telegram не подключён. Добавьте его в кабинете (вкладка «Каналы») "
            "или задайте TELEGRAM_BOT_TOKEN и строку в channel_accounts"
        )
        return 1

    try:
        me = channel.get_me()  # type: ignore[attr-defined]
        log.info("бот: @%s (%s)", me.get("username"), me.get("first_name"))
    except Exception as exc:  # noqa: BLE001
        log.error("не удалось проверить токен: %s", exc)
        return 1

    # вебхук должен быть снят, иначе Telegram не отдаёт обновления
    try:
        channel.delete_webhook()  # type: ignore[attr-defined]
        log.info("вебхук снят, перехожу на длинный опрос")
    except Exception as exc:  # noqa: BLE001
        log.warning("не удалось снять вебхук: %s", exc)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    llm = LlmClient(settings.llm)
    if not llm.available:
        log.warning("модель не настроена: бот будет отвечать по данным без модели")

    offset: int | None = None
    account_id = kb_repo.channel_account_id(org, "telegram")
    log.info("слушаю сообщения. Ctrl+C для остановки")

    while _running:
        try:
            updates = channel.get_updates(  # type: ignore[attr-defined]
                offset=offset, timeout=settings.telegram.poll_timeout
            )
        except Exception as exc:  # noqa: BLE001
            log.error("ошибка опроса: %s", exc)
            time.sleep(3)
            continue

        for update in updates:
            offset = int(update["update_id"]) + 1
            incoming = channel.parse_incoming(update)
            if not incoming:
                continue

            log.info("сообщение от %s: %s", incoming.sender_name, incoming.text[:80])
            try:
                result = handle_incoming(
                    org=org, llm=llm, provider="telegram",
                    external_conversation_id=incoming.external_conversation_id,
                    text=incoming.text,
                    channel_account_id=account_id,
                    today=date.today().isoformat(),
                    external_message_id=incoming.external_message_id,
                )
            except Exception as exc:  # noqa: BLE001
                log.exception("не удалось обработать сообщение")
                result = None
                reply = "Извините, произошла ошибка. Попробуйте ещё раз."
            else:
                reply = result.reply

            if reply:
                delivered = channel.send_reply(
                    incoming.external_conversation_id, reply
                )
                conv = conv_repo.find_conversation(
                    org, "telegram", incoming.external_conversation_id
                )
                if conv:
                    history = conv_repo.history(org, conv["id"], limit=1)
                    if history:
                        conv_repo.set_message_status(
                            org, history[0].id,
                            "delivered" if delivered else "failed",
                        )
                log.info("ответ отправлен: %s", "да" if delivered else "нет")

    close_pool()
    return 0


if __name__ == "__main__":
    sys.exit(main())
