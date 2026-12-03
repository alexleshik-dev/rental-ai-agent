"""Проверка инструментов бота: то, чем модель берёт данные из базы.

Модель не вызывается: инструменты дёргаем напрямую. Проверяем, что они
работают с реальной базой и не позволяют выдумать данные.
run_tool возвращает строку JSON и ошибки тоже кладёт в неё: так модель
их видит и может объяснить клиенту, а не падать.
"""

from __future__ import annotations

import json
from datetime import date
from uuid import UUID, uuid4

import pytest

from app.repo import conversations as conv_repo
from app.repo import leads as lead_repo
from app.tools import TOOL_SCHEMAS, ToolContext, run_tool


@pytest.fixture(scope="module")
def org() -> UUID:
    return UUID("11111111-1111-1111-1111-111111111111")


@pytest.fixture
def ctx(org: UUID) -> ToolContext:
    """Свой диалог для каждого теста, чтобы тесты не мешали друг другу."""
    conv_id = conv_repo.get_or_create_conversation(
        org, None, "webchat", f"test-{uuid4()}"
    )
    return ToolContext(
        org=org, conversation_id=conv_id, provider="webchat", today=date(2026, 10, 16)
    )


def call(ctx: ToolContext, name: str, args: dict | None = None) -> dict:
    """Вызывает инструмент и разбирает ответ. Бросает AssertionError при ошибке."""
    raw = run_tool(ctx, name, args or {})
    data = json.loads(raw)
    assert "error" not in data, f"{name} вернул ошибку: {data.get('error')}"
    return data


def call_error(ctx: ToolContext, name: str, args: dict | None = None) -> str:
    """Вызывает инструмент, ожидая ошибку. Возвращает текст ошибки."""
    raw = run_tool(ctx, name, args or {})
    data = json.loads(raw)
    assert "error" in data, f"{name} должен был вернуть ошибку, но вернул: {data}"
    return data["error"]


def names() -> set[str]:
    return {schema["function"]["name"] for schema in TOOL_SCHEMAS}


# ---------------------------------------------------------------------------
# Схемы для модели
# ---------------------------------------------------------------------------
def test_схемы_описывают_нужные_инструменты():
    assert names() == {
        "save_request", "search_units", "unit_details", "calc_price",
        "search_knowledge", "create_booking_request", "list_cities",
    }


def test_каждая_схема_имеет_описание():
    for schema in TOOL_SCHEMAS:
        function = schema["function"]
        assert function["description"], f"нет описания у {function['name']}"
        assert function["parameters"]["type"] == "object"


# ---------------------------------------------------------------------------
# save_request
# ---------------------------------------------------------------------------
def test_сохранение_запроса_чинит_год_из_прошлого(ctx):
    """Клиент называет даты без года, модель может прислать прошлый год."""
    result = call(ctx, "save_request", {
        "check_in": "2024-11-20",
        "check_out": "2024-11-23",
        "guests": 2,
        "max_price_per_night": 5000,
    })
    saved = result["saved"]
    assert saved["check_in"] == "2026-11-20", "год должен быть исправлен на текущий"
    assert saved["check_out"] == "2026-11-23"
    assert saved["guests"] == 2
    # рубли от клиента храним в копейках
    assert saved["max_price_minor"] == 500000


def test_сохранение_дополняется_новыми_полями(ctx):
    call(ctx, "save_request", {"guests": 2})
    result = call(ctx, "save_request", {"check_in": "2026-11-20"})
    assert result["saved"]["guests"] == 2, "прежние поля не должны теряться"
    assert result["saved"]["check_in"] == "2026-11-20"


def test_дата_выезда_раньше_заезда_отклоняется(ctx):
    error = call_error(ctx, "save_request", {
        "check_in": "2026-11-23", "check_out": "2026-11-20",
    })
    assert "выезд" in error.lower()


def test_неизвестный_инструмент_даёт_понятную_ошибку(ctx):
    error = call_error(ctx, "delete_everything")
    assert "не существует" in error


# ---------------------------------------------------------------------------
# search_units
# ---------------------------------------------------------------------------
def test_поиск_вариантов_берёт_данные_из_базы(ctx):
    call(ctx, "save_request", {
        "check_in": "2026-11-20", "check_out": "2026-11-23",
        "guests": 2, "max_price_per_night": 5000,
    })
    result = call(ctx, "search_units")
    assert result["found"] > 0
    first = result["offers"][0]
    for field in ("unit_id", "property", "unit", "total", "per_night", "nights"):
        assert field in first, f"нет поля {field}"
    assert first["total"].endswith("₽")
    assert first["nights"] == 3


def test_поиск_без_дат_просит_их_у_клиента(ctx):
    error = call_error(ctx, "search_units")
    assert "дат" in error.lower()


def test_поиск_без_гостей_просит_их_у_клиента(ctx):
    call(ctx, "save_request", {"check_in": "2026-11-20", "check_out": "2026-11-23"})
    error = call_error(ctx, "search_units")
    assert "гост" in error.lower()


def test_поиск_запоминает_варианты_для_следующих_шагов(ctx):
    call(ctx, "save_request", {
        "check_in": "2026-11-20", "check_out": "2026-11-23", "guests": 2,
    })
    call(ctx, "search_units")
    assert ctx.last_offers, "показанные варианты должны остаться в контексте"
    assert ctx.offered_unit_ids


def test_занятые_даты_дают_честный_ответ(ctx):
    call(ctx, "save_request", {
        "check_in": "2026-11-20", "check_out": "2026-11-23",
        "guests": 2, "max_price_per_night": 100,
    })
    result = call(ctx, "search_units")
    assert result["found"] == 0
    assert result["message"], "должна быть причина, которую можно сказать клиенту"


# ---------------------------------------------------------------------------
# unit_details и calc_price
# ---------------------------------------------------------------------------
def test_детали_по_названию_из_прошлого_сообщения(ctx):
    """Клиент называет квартиру словами: «беру Студию у Баумана»."""
    call(ctx, "save_request", {
        "check_in": "2026-11-20", "check_out": "2026-11-23", "guests": 2,
    })
    call(ctx, "search_units")
    result = call(ctx, "unit_details", {"unit_name": "Студия у Баумана"})
    assert "Студия" in result["unit"]
    assert result["deposit"].endswith("₽") or result["deposit"] == "без залога"
    assert result["house_rules"]
    assert result["total_for_dates"].endswith("₽")


def test_детали_по_неизвестному_названию_дают_подсказку(ctx):
    error = call_error(ctx, "unit_details", {"unit_name": "Пентхаус на Луне"})
    assert "не найден" in error.lower()


def test_расчёт_цены_совпадает_с_поиском(ctx):
    call(ctx, "save_request", {
        "check_in": "2026-11-20", "check_out": "2026-11-23", "guests": 2,
    })
    found = call(ctx, "search_units")
    unit = found["offers"][0]
    calculated = call(ctx, "calc_price", {"unit_id": unit["unit_id"]})
    assert calculated["total"] == unit["total"]
    assert len(calculated["by_night"]) == 3


# ---------------------------------------------------------------------------
# search_knowledge
# ---------------------------------------------------------------------------
def test_поиск_ответа_в_базе_знаний(ctx):
    result = call(ctx, "search_knowledge", {"query": "какой залог"})
    assert result["found"] > 0
    assert result["answers"][0]["answer"]


def test_пустой_запрос_в_базу_знаний_отклоняется(ctx):
    error = call_error(ctx, "search_knowledge", {"query": "   "})
    assert "вопрос" in error.lower()


# ---------------------------------------------------------------------------
# create_booking_request
# ---------------------------------------------------------------------------
def test_заявка_создаётся_с_бронью_и_гостем(ctx, org):
    call(ctx, "save_request", {
        "check_in": "2026-11-27", "check_out": "2026-11-30", "guests": 2,
    })
    call(ctx, "search_units")
    result = call(ctx, "create_booking_request", {
        "unit_name": "Студия у Баумана",
        "guest_name": "Проверка",
        "guest_phone": "+79990000001",
    })
    assert result["saved"] is True
    assert result["total"].endswith("₽")

    lead = lead_repo.latest_lead_for_conversation(org, ctx.conversation_id)
    assert lead is not None
    assert lead["status"] == "ready_to_pay"
    assert lead["booking_id"] is not None

    detailed = lead_repo.get_lead(org, lead["id"])
    assert detailed is not None
    assert detailed["guest_id"] is not None

    listed = lead_repo.list_leads(org, limit=200)
    ours = next(r for r in listed if r["id"] == lead["id"])
    assert ours["guest_name"] == "Проверка"
    assert ours["unit_name"] == "Студия у Баумана"
    assert ours["booking_status"] == "requested"
    assert ours["total_display"].endswith("₽")


def test_вторая_заявка_в_том_же_диалоге_не_создаётся(ctx):
    """Клиент может повторить «беру»: вторую заявку создавать не нужно.

    Берём даты, которые не использует тест выше: брони в базе общие для всех тестов.
    """
    call(ctx, "save_request", {
        "check_in": "2026-12-04", "check_out": "2026-12-07", "guests": 2,
    })
    found = call(ctx, "search_units")
    assert found["found"] > 0
    unit = found["offers"][0]["unit"]

    first = call(ctx, "create_booking_request", {"unit_name": unit})
    second = call(ctx, "create_booking_request", {"unit_name": unit})
    assert second["already_exists"] is True
    assert second["lead_id"] == first["lead_id"]


def test_заявка_без_дат_отклоняется(ctx):
    error = call_error(ctx, "create_booking_request", {"unit_name": "Студия у Баумана"})
    assert "данных" in error.lower()
