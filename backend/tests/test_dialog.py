"""Проверка ядра диалога без обращения к настоящей модели.

Модель подменяется заглушкой: так проверяется именно наша логика —
страховки, сохранение сообщений и защита от выдуманных сумм.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.agent import dialog as dialog_mod
from app.agent.dialog import handle_incoming
from app.llm.client import LlmReply, ToolCall
from app.repo import conversations as conv_repo
from app.repo import leads as lead_repo


class FakeLlm:
    """Заглушка модели: отдаёт заранее заданные ответы по очереди."""

    def __init__(self, replies: list[LlmReply]) -> None:
        self.replies = list(replies)
        self.calls: list[list[dict[str, Any]]] = []

    @property
    def available(self) -> bool:
        return True

    def chat(self, messages, tools=None):  # noqa: ANN001, ARG002
        self.calls.append([dict(m) for m in messages])
        if not self.replies:
            return LlmReply(content="Хорошо, уточню у менеджера.", tool_calls=[])
        return self.replies.pop(0)


class FailingLlm:
    """Модель недоступна: проверяем поведение при отказе."""

    @property
    def available(self) -> bool:
        return False

    def chat(self, messages, tools=None):  # noqa: ANN001, ARG002
        from app.llm import LlmError

        raise LlmError("провайдер недоступен")


@pytest.fixture(scope="module")
def org() -> UUID:
    return UUID("11111111-1111-1111-1111-111111111111")


@pytest.fixture
def conv_id(org: UUID) -> str:
    return f"test-dialog-{uuid4()}"


def run(org: UUID, conv: str, text: str, llm) -> Any:  # noqa: ANN001
    return handle_incoming(
        org=org, llm=llm, provider="webchat", external_conversation_id=conv,
        text=text, today="2026-10-16",
    )


def text_reply(content: str) -> LlmReply:
    return LlmReply(content=content, tool_calls=[])


def tool_reply(name: str, args: dict, call_id: str = "c1") -> LlmReply:
    import json

    return LlmReply(
        content="",
        tool_calls=[ToolCall(id=call_id, name=name, arguments=json.dumps(args))],
    )


# ---------------------------------------------------------------------------
# Обычный ход
# ---------------------------------------------------------------------------
def test_ответ_модели_сохраняется_в_переписку(org, conv_id):
    llm = FakeLlm([text_reply("Здравствуйте! Назовите даты и число гостей.")])
    result = run(org, conv_id, "Здравствуйте", llm)

    assert result.reply == "Здравствуйте! Назовите даты и число гостей."
    assert result.used_fallback is False

    history = conv_repo.history(org, result.conversation_id, limit=10)
    assert [m.direction for m in history] == ["inbound", "outbound"]
    assert history[0].body == "Здравствуйте"
    assert history[1].body == result.reply


def test_при_недоступной_модели_бот_отвечает_по_данным(org, conv_id):
    """Деградация: без модели бот всё равно просит недостающие данные."""
    result = run(org, conv_id, "Здравствуйте", FailingLlm())

    assert result.used_fallback is True
    assert result.error
    assert "даты" in result.reply.lower() or "заезд" in result.reply.lower()


# ---------------------------------------------------------------------------
# Страховка 1: подбор вариантов, если модель забыла
# ---------------------------------------------------------------------------
def test_бот_сам_подбирает_варианты_если_модель_забыла(org, conv_id):
    """Модель сохранила параметры, но собралась спросить город вместо подбора.

    Страховка должна вызвать search_units, и клиент получит варианты.
    """
    llm = FakeLlm([
        tool_reply("save_request", {
            "check_in": "2026-12-11", "check_out": "2026-12-14",
            "guests": 2, "max_price_per_night": 5000,
        }),
        text_reply("А в каком городе ищете?"),
        text_reply("Вот варианты на ваши даты: Студия у Баумана и Смежная комната."),
    ])

    result = run(org, conv_id, "Нужна квартира на двоих с 20 по 23 ноября до 5000", llm)

    names = [c["name"] for c in result.tool_calls]
    assert "search_units" in names, "страховка должна подобрать варианты"
    assert any(c.get("by") == "guard" for c in result.tool_calls)
    assert "Студия у Баумана" in result.reply


# ---------------------------------------------------------------------------
# Страховка 2: оформление заявки при явном согласии
# ---------------------------------------------------------------------------
def test_бот_сам_оформляет_заявку_при_слове_беру(org, conv_id):
    """Клиент сказал «беру», модель забыла создать заявку.

    Страховка должна оформить заявку и попросить модель пересказать факт.
    """
    llm = FakeLlm([
        tool_reply("save_request", {
            "check_in": "2026-12-11", "check_out": "2026-12-14", "guests": 2,
        }),
        tool_reply("search_units", {}, call_id="c2"),
        text_reply("Отлично! Оформлять заявку?"),  # модель не создала заявку
        text_reply("Готово, заявка сохранена. Подтверждение через менеджера."),
    ])

    result = run(org, conv_id, "Беру Студию у Баумана, меня зовут Алексей, телефон +79001234567", llm)

    created = [c for c in result.tool_calls if c["name"] == "create_booking_request"]
    assert created, "страховка должна создать заявку"
    assert created[0]["by"] == "guard"
    assert created[0]["arguments"]["unit_name"] == "Студия у Баумана"
    assert created[0]["arguments"]["guest_name"] == "Алексей"
    assert created[0]["arguments"]["guest_phone"] == "+79001234567"

    lead = lead_repo.latest_lead_for_conversation(org, result.conversation_id)
    assert lead is not None
    assert lead["booking_id"] is not None


def test_без_согласия_заявка_не_создаётся(org, conv_id):
    """Если клиент просто спросил про вариант, заявку создавать рано."""
    llm = FakeLlm([
        tool_reply("save_request", {
            "check_in": "2026-12-11", "check_out": "2026-12-14", "guests": 2,
        }),
        tool_reply("search_units", {}, call_id="c2"),
        text_reply("Студия у Баумана стоит 10 500 ₽, залог 4000 ₽."),
        text_reply("Что скажете по этому варианту?"),
    ])

    result = run(org, conv_id, "А сколько стоит Студия у Баумана?", llm)

    assert not [c for c in result.tool_calls if c["name"] == "create_booking_request"]
    lead = lead_repo.latest_lead_for_conversation(org, result.conversation_id)
    assert lead is None or lead["booking_id"] is None


# ---------------------------------------------------------------------------
# Страховка 3: ответ по базе знаний
# ---------------------------------------------------------------------------
def test_бот_сам_ищет_ответ_на_вопрос_о_правилах(org, conv_id):
    """Вопрос про залог: страховка обращается к базе знаний."""
    llm = FakeLlm([
        text_reply("Залог зависит от объекта."),
        text_reply("Залог 4000 ₽, возвращается после выезда."),
    ])

    result = run(org, conv_id, "Какой залог и во сколько заезд?", llm)

    names = [c["name"] for c in result.tool_calls]
    assert "search_knowledge" in names


# ---------------------------------------------------------------------------
# Защита от повторной обработки
# ---------------------------------------------------------------------------
def test_повторное_входящее_не_обрабатывается_дважды(org, conv_id):
    """Телеграм может прислать один и тот же update дважды."""
    first = handle_incoming(
        org=org, llm=FakeLlm([text_reply("Первый ответ.")]), provider="webchat",
        external_conversation_id=conv_id, text="Здравствуйте",
        today="2026-10-16", external_message_id="msg-42",
    )
    assert first.reply == "Первый ответ."

    second = handle_incoming(
        org=org, llm=FakeLlm([text_reply("Второй ответ.")]), provider="webchat",
        external_conversation_id=conv_id, text="Здравствуйте",
        today="2026-10-16", external_message_id="msg-42",
    )
    assert second.reply == "Первый ответ.", "должен вернуться прежний ответ"
    assert second.error == "duplicate_inbound"


def test_пустое_сообщение_отклоняется(org, conv_id):
    with pytest.raises(ValueError, match="пустое"):
        run(org, conv_id, "   ", FakeLlm([]))


# ---------------------------------------------------------------------------
# Проверка выдуманных сумм
# ---------------------------------------------------------------------------
def test_подозрительная_сумма_попадает_в_лог(org, conv_id, caplog):
    """Сумма, которой нет среди посчитанных, логируется.

    Сообщение без слов-вопросов, чтобы страховка поиска по базе не сработала
    и ответ модели дошёл до проверки сумм.
    """
    llm = FakeLlm([text_reply("Этот вариант стоит 99 000 ₽ за ночь.")])
    with caplog.at_level("WARNING"):
        run(org, conv_id, "Спасибо, принял", llm)
    assert any("99 000" in record.message for record in caplog.records)


def test_сумма_названная_клиентом_не_считается_выдумкой(org, conv_id, caplog):
    """Клиент сам назвал бюджет, бот может его повторить."""
    llm = FakeLlm([text_reply("Ищу в пределах 5000 ₽ за ночь.")])
    with caplog.at_level("WARNING"):
        run(org, conv_id, "Спасибо, принял, 5000 подходит", llm)
    assert not any("5000" in record.message for record in caplog.records)


def test_подбор_не_повторяется_когда_клиент_задал_вопрос(org, conv_id):
    """Клиент спросил про залог вторым сообщением: ответ должен быть про залог.

    Раньше страховка подбора срабатывала в каждом ходе заново и перебивала
    прямой ответ на вопрос клиента ценами, которые уже показывали.
    """
    conv_repo.save_message(
        org, conv_repo.get_or_create_conversation(org, None, "webchat", conv_id),
        "outbound", "Нашёл вариант: Студия у Баумана, 3 500 ₽ за ночь, итого 10 500 ₽.",
    )

    # первый ответ модели, затем ответ после подсказки из базы знаний
    llm = FakeLlm([
        text_reply("Уточню."),
        text_reply("Залог 5 000 ₽, заезд с 14:00, выезд до 12:00."),
    ])
    result = run(org, conv_id, "А какой залог и во сколько заезд?", llm)

    # страховка не должна была подмешивать подбор вариантов
    assert not any(
        c["name"] == "search_units" and c.get("by") == "guard"
        for c in result.tool_calls
    ), "подбор не должен повторяться, варианты уже показаны"
    assert "залог" in result.reply.lower() or "14:00" in result.reply


def test_длинные_тире_убираются_из_ответа(org, conv_id):
    """Клиент не должен видеть машинное длинное тире в ответе бота."""
    llm = FakeLlm([
        text_reply("Студия у Баумана — 3 500 ₽ за ночь — залог 4 000 ₽."),
    ])
    # формулировка без слов-вопросов: иначе страховка поиска по базе
    # подмешает свой ответ и тест будет проверять не то
    result = run(org, conv_id, "Расскажи про студию у Баумана", llm)
    assert "—" not in result.reply, f"длинное тире осталось: {result.reply}"
    assert "Студия у Баумана" in result.reply


def test_чистка_языка_не_ломает_текст():
    """Проверка самой чистки: смысл и суммы сохраняются."""
    text = "Залог — 5 000 ₽\nЗаезд — с 14:00"
    cleaned = dialog_mod._humanize(text)
    assert "—" not in cleaned
    assert "5 000 ₽" in cleaned
    assert "14:00" in cleaned
    assert " ," not in cleaned
    assert "  " not in cleaned


def test_диапазон_дат_пишется_плотным_дефисом():
    """«20 — 23 ноября» должно стать «20-23 ноября», без пробелов вокруг."""
    assert dialog_mod._humanize("Даты: 20 — 23 ноября") == "Даты: 20-23 ноября"
    assert dialog_mod._humanize("Даты: 20–23 ноября") == "Даты: 20-23 ноября"


def test_цена_за_ночь_округлённая_не_считается_выдумкой(org, conv_id, caplog):
    """11 900 за 3 ночи это 3 966 и 3 967: бот вправе округлить.

    Проверяем через настоящий путь: модель сохраняет запрос, ищет варианты
    и называет цену за ночь округлённой.
    """
    llm = FakeLlm([
        tool_reply("save_request", {
            "check_in": "2026-12-11", "check_out": "2026-12-14", "guests": 2,
        }, "c1"),
        tool_reply("search_units", {}, "c2"),
        text_reply("Смежная комната: итого 11 900 ₽, это 3 967 ₽ за ночь."),
    ])
    with caplog.at_level("WARNING"):
        result = run(org, conv_id, "Ищу на двоих с 11 по 14 декабря", llm)

    assert "11 900" in result.reply
    assert "11 900, которой нет" not in caplog.text, caplog.text


def test_суммы_из_полного_ответа_инструмента_не_считаются_выдумкой(org, conv_id, caplog):
    """Доплата из базы знаний лежит дальше 400 символов ответа инструмента."""
    from app.tools import ToolContext, run_tool
    from uuid import uuid4

    ctx = ToolContext(org=org, conversation_id=uuid4(), provider="webchat")
    result = run_tool(ctx, "search_knowledge", {"query": "ранний заезд"})
    amounts = dialog_mod._amounts_in_result(result)
    assert amounts, f"в ответе инструмента должны быть суммы: {result[:200]}"


def test_цена_из_прошлого_ответа_не_считается_выдумкой(org, conv_id, caplog):
    """Во втором ходе бот повторяет цену, показанную в первом.

    Состояние прошлого хода недоступно, поэтому суммы надо брать ещё и из
    переписки: иначе проверка ругается на честный повтор.
    """
    conv = conv_repo.get_or_create_conversation(org, None, "webchat", conv_id)
    conv_repo.save_message(
        org, conv, "outbound",
        "Смежная комната: 3 967 ₽ за ночь, итого 11 900 ₽ за 3 ночи.",
    )

    llm = FakeLlm([
        text_reply("Напоминаю: 3 967 ₽ за ночь, всего 11 900 ₽."),
    ])
    with caplog.at_level("WARNING"):
        result = run(org, conv_id, "Расскажи про смежную комнату", llm)

    assert "3 967" in result.reply
    assert "нет среди посчитанных" not in caplog.text, caplog.text


def test_выдуманная_сумма_всё_ещё_ловится(org, conv_id, caplog):
    """Проверка не должна ослабнуть: незнакомая сумма по-прежнему в логе."""
    llm = FakeLlm([
        text_reply("Этот вариант стоит 99 000 ₽ за ночь."),
    ])
    with caplog.at_level("WARNING"):
        run(org, conv_id, "Расскажи про смежную комнату", llm)

    assert "99 000" in caplog.text, "выдуманная сумма должна попадать в лог"


def test_заявка_создаётся_когда_клиент_назвал_вариант_не_сразу(org, conv_id):
    """Подбор был раньше, «беру» пришло следующим сообщением.

    Состояние прошлого хода недоступно, поэтому страховка должна сама
    повторить подбор и найти названный клиентом вариант.
    """
    conv = conv_repo.get_or_create_conversation(org, None, "webchat", conv_id)
    # сохраняем запрос так, как его оставил бы прошлый ход
    run(org, conv_id, "Сохрани параметры", FakeLlm([
        tool_reply("save_request", {
            "check_in": "2026-12-11", "check_out": "2026-12-14",
            "guests": 2, "city": "Санкт-Петербург",
        }, "s1"),
        text_reply("Параметры сохранил."),
    ]))

    llm = FakeLlm([text_reply("Уточните идентификатор варианта.")])
    result = run(org, conv_id, "Беру смежную комнату, меня зовут Роман", llm)

    lead = lead_repo.latest_lead_for_conversation(org, conv)
    assert lead is not None
    assert lead.get("booking_id"), (
        f"заявка должна быть создана, ответ бота: {result.reply}"
    )
    assert any(c["name"] == "create_booking_request" for c in result.tool_calls)


def test_разметка_снимается_из_ответа(org, conv_id):
    """Клиент читает ответ в мессенджере, где звёздочки видны как символы.

    Если модель всё же написала разметку, до клиента она дойти не должна.
    """
    llm = FakeLlm([
        text_reply(
            "**Студия на Невском**\n"
            "## Условия\n"
            "Заезд с 14:00, `залог` 5 000 ₽, __тишина__ после 23:00"
        ),
    ])
    result = run(org, conv_id, "Расскажи про студию", llm)

    assert "**" not in result.reply
    assert "##" not in result.reply
    assert "`" not in result.reply
    assert "__" not in result.reply
    # сам текст и смысл остались
    assert "Студия на Невском" in result.reply
    assert "залог" in result.reply
    assert "5 000" in result.reply


def test_валюта_в_ответе_приводится_к_одному_виду():
    """Модель пересказывает суммы своими словами и пишет «руб» вместо «₽»,
    хотя инструменты отдают готовую строку. Кабинет и Telegram должны
    показывать одну и ту же запись.
    """
    from app.text import humanize

    assert humanize("Итого 10 500 руб за 3 ночи") == "Итого 10 500\u00a0₽ за 3 ночи"
    assert humanize("Залог 4000 рублей") == "Залог 4000\u00a0₽"
    assert humanize("до 5000 рублей за ночь") == "до 5000\u00a0₽ за ночь"
    assert humanize("базовая 3500 р. в сутки") == "базовая 3500\u00a0₽ в сутки"

    # запятая как разделитель разрядов не должна остаться в сумме
    assert humanize("10,500 руб") == "10\u00a0500\u00a0₽"

    # уже правильная запись не портится
    assert humanize("Цена 11 900 ₽ уже с налогом") == "Цена 11 900 ₽ уже с налогом"
