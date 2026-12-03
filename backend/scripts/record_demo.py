"""Запись демонстрационного ролика: живой диалог с ботом и просмотр его в кабинете.

Порядок как в задании: сначала клиент общается с ботом, потом в кабинете видно
эту переписку и сохранённую заявку. Дальше короткий проход по остальным экранам.

Вместе с видео скрипт пишет timeline.json: время начала каждого раздела от
старта записи. build_video.py берёт подписи оттуда, поэтому при перезаписи
ролика подписи не разъезжаются.

Запуск: .venv/bin/python scripts/record_demo.py
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

BASE = "http://127.0.0.1:8080"
OUT = Path("/root/rental-agent/demo")
RAW = OUT / "raw"
TIMELINE = OUT / "timeline.json"

WIDTH, HEIGHT = 1440, 900

# Подписи разделов: каждая держится от начала своего раздела до начала следующего.
CAPTIONS: dict[str, str] = {
    "chat_start": "Демонстрационный канал: клиент пишет боту так же, как в Telegram",
    "chat_ask": "Клиент называет даты, число гостей и бюджет",
    "chat_answer": "Бот берёт свободные варианты и цены из базы, а не придумывает их",
    "chat_knowledge": "Ответ про залог и время заезда приходит из базы знаний",
    "chat_booking": "Клиент выбрал вариант: бот сохраняет заявку с параметрами проживания",
    "conversations": "Кабинет: переписки клиентов с ботом",
    "conversation": "Открываем диалог: видно каждое сообщение клиента и ответ бота",
    "leads": "Заявки: та самая заявка из диалога, с суммой и статусом",
    "lead": "Карточка заявки: параметры проживания, бронь и переписка целиком",
    "dashboard": "Обзор: сводка по обращениям и заявкам",
    "catalog": "Объекты и цены: каталог, по которому бот подбирает варианты",
    "knowledge": "Типовые вопросы: база знаний для ответов клиентам",
    "settings": "Инструкция боту: правила диалога задаются из кабинета",
    "channels": "Каналы: телеграм и веб-чат, добавление нового не трогает ядро",
}

MARKS: list[dict[str, object]] = []
START = 0.0


def click_text(page: Page, needle: str) -> bool:
    """Нажимает пункт меню по вхождению текста.

    page.click() не годится: пункты PrimeVue содержат иконки, поэтому
    ищем по подстроке прямо в DOM.
    """
    return bool(
        page.evaluate(
            """(needle) => {
                const nodes = Array.from(document.querySelectorAll('a, span, li, button'));
                const target = nodes.find((n) => (n.innerText || '').includes(needle));
                if (!target) return false;
                target.click();
                return true;
            }""",
            needle,
        )
    )


def pause(page: Page, seconds: float) -> None:
    page.wait_for_timeout(int(seconds * 1000))


def scroll(page: Page, top: int, wait: float = 3.0) -> None:
    page.evaluate(f"() => window.scrollTo({{top: {top}, behavior: 'smooth'}})")
    pause(page, wait)


def scroll_to_bottom(page: Page, wait: float = 2.0) -> None:
    page.evaluate("() => window.scrollTo({top: document.body.scrollHeight, behavior: 'smooth'})")
    pause(page, wait)


def mark(key: str) -> None:
    """Отмечает начало раздела: секунды от старта записи."""
    MARKS.append({"key": key, "at": round(time.monotonic() - START, 2)})


def type_and_send(page: Page, text: str) -> int:
    """Набирает сообщение в веб-чате и отправляет. Возвращает число ответов до отправки."""
    before = int(page.evaluate("() => document.querySelectorAll('.chat__bubble--out').length"))
    page.evaluate(
        """(text) => {
            const field = document.querySelector('.chat__field');
            const setter = Object.getOwnPropertyDescriptor(
                window.HTMLTextAreaElement.prototype, 'value').set;
            setter.call(field, text);
            field.dispatchEvent(new Event('input', { bubbles: true }));
            field.focus();
        }""",
        text,
    )
    pause(page, 1.4)
    page.evaluate("() => document.querySelector('.chat__send').click()")
    return before


def wait_for_reply(page: Page, before: int, timeout: float = 90.0) -> None:
    """Ждёт ответа бота. Так длительность ролика не зависит от скорости модели."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ready = page.evaluate(
            """(before) => {
                const answers = document.querySelectorAll('.chat__bubble--out').length;
                const typing = !!document.querySelector('.chat__typing');
                return answers > before && !typing;
            }""",
            before,
        )
        if ready:
            return
        page.wait_for_timeout(500)
    raise RuntimeError("бот не ответил за отведённое время")


def first_row(page: Page, selector: str) -> None:
    page.evaluate(
        f"""() => {{
            const node = document.querySelector('{selector}');
            if (node) node.click();
        }}"""
    )


def main() -> None:
    global START
    if RAW.exists():
        shutil.rmtree(RAW)
    RAW.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT},
            record_video_dir=str(RAW),
            record_video_size={"width": WIDTH, "height": HEIGHT},
            locale="ru-RU",
        )
        # запись идёт с момента создания контекста: отсчёт времени ведём отсюда
        START = time.monotonic()
        page = context.new_page()

        # --- Диалог с ботом: клиент обращается как в жизни -----------------
        page.goto(f"{BASE}/chat", wait_until="domcontentloaded")
        pause(page, 6)
        mark("chat_start")

        before = type_and_send(
            page,
            "Здравствуйте! Нужна квартира на двоих с 20 по 23 ноября, "
            "до 5000 рублей за ночь. Что можете предложить?",
        )
        mark("chat_ask")
        wait_for_reply(page, before)
        scroll_to_bottom(page, 3)
        mark("chat_answer")
        pause(page, 8)

        before = type_and_send(page, "А какой залог и во сколько заезд?")
        wait_for_reply(page, before)
        scroll_to_bottom(page, 3)
        mark("chat_knowledge")
        pause(page, 6)

        # подпись про выбор варианта должна появиться тогда, когда клиент пишет,
        # а не после ответа бота: иначе она описывает уже другой экран
        mark("chat_booking")
        before = type_and_send(
            page, "Беру смежную комнату, меня зовут Ирина, телефон +7 916 555-44-33"
        )
        wait_for_reply(page, before)
        scroll_to_bottom(page, 3)
        pause(page, 9)

        # --- Кабинет: переписка и заявка из этого диалога ------------------
        click_text(page, "Переписки")
        pause(page, 1.2)
        mark("conversations")
        pause(page, 8)
        first_row(page, "table tbody tr a")
        pause(page, 1.2)
        mark("conversation")
        pause(page, 8)
        scroll(page, 700, 5)
        scroll(page, 0, 3)

        click_text(page, "Заявки")
        pause(page, 1.2)
        mark("leads")
        pause(page, 8)
        first_row(page, "table tbody tr a")
        pause(page, 1.2)
        mark("lead")
        pause(page, 7)
        scroll(page, 700, 5)
        scroll(page, 1400, 6)
        scroll(page, 0, 3)

        # --- Остальные экраны кабинета ------------------------------------
        click_text(page, "Обзор")
        pause(page, 1.2)
        mark("dashboard")
        pause(page, 6)

        click_text(page, "Объекты и цены")
        pause(page, 1.2)
        mark("catalog")
        pause(page, 7)

        click_text(page, "Типовые вопросы")
        pause(page, 1.2)
        mark("knowledge")
        pause(page, 6)

        click_text(page, "Инструкция боту")
        pause(page, 1.2)
        mark("settings")
        pause(page, 6)

        click_text(page, "Каналы")
        pause(page, 1.2)
        mark("channels")
        pause(page, 10)

        video = page.video
        context.close()
        browser.close()

        if video:
            saved = Path(video.path())
            target = OUT / "demo_raw.webm"
            shutil.move(str(saved), str(target))
            print("запись:", target)

    for item in MARKS:
        item["text"] = CAPTIONS.get(str(item["key"]), "")
    TIMELINE.write_text(json.dumps(MARKS, ensure_ascii=False, indent=2), encoding="utf-8")
    print("разделов:", len(MARKS), "->", TIMELINE)


if __name__ == "__main__":
    main()
