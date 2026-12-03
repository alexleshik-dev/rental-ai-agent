"""Проверка кабинетных запросов: настройки, каналы, база знаний.

Здесь проверяется согласование кода со схемой из задания: статусы каналов,
приватность токена и поиск по типовым вопросам живым языком.
"""

from __future__ import annotations

from uuid import UUID

import pytest

from app.repo import knowledge as kb_repo


@pytest.fixture(scope="module")
def org() -> UUID:
    return UUID("11111111-1111-1111-1111-111111111111")


# ---------------------------------------------------------------------------
# Настройки бота
# ---------------------------------------------------------------------------
def test_настройки_читаются_и_обновляются(org):
    before = kb_repo.get_settings(org)
    assert "instructions" in before

    updated = kb_repo.update_settings(
        org, instructions="Проверочная инструкция", greeting="Привет!"
    )
    assert updated["instructions"] == "Проверочная инструкция"
    assert updated["greeting"] == "Привет!"

    again = kb_repo.get_settings(org)
    assert again["instructions"] == "Проверочная инструкция"

    # вернули как было, чтобы не мешать другим тестам и демонстрации
    kb_repo.update_settings(
        org,
        instructions=before.get("instructions") or "",
        greeting=before.get("greeting") or "",
    )


def test_история_изменений_инструкции_ведётся(org):
    kb_repo.update_settings(org, instructions="Версия для истории")
    history = kb_repo.settings_history(org, limit=5)
    assert history, "запись об изменении должна появиться"
    assert any("Версия для истории" == (h["instructions"] or "") for h in history)


# ---------------------------------------------------------------------------
# Каналы
# ---------------------------------------------------------------------------
def test_каналы_отдают_признак_токена_но_не_сам_токен(org):
    channels = kb_repo.list_channels(org)
    assert channels, "каналы из сидов должны быть"
    for channel in channels:
        assert "bot_token" not in channel, "токен не должен попадать в выборку кабинета"
        assert "has_token" in channel


def test_статусы_каналов_соответствуют_схеме(org):
    """В схеме задания допустимы connected, disconnected, error, disabled."""
    allowed = {"connected", "disconnected", "error", "disabled"}
    for channel in kb_repo.list_channels(org):
        assert channel["status"] in allowed, f"недопустимый статус: {channel['status']}"


def test_создание_и_выключение_канала(org):
    created = kb_repo.create_channel(
        org, "webchat", "Проверочный канал", is_active=True
    )
    assert created["status"] == "connected", "включённый канал должен быть connected"

    disabled = kb_repo.update_channel(org, created["id"], is_active=False)
    assert disabled is not None
    assert disabled["status"] == "disabled"

    assert kb_repo.delete_channel(org, created["id"]) is True
    assert kb_repo.delete_channel(org, created["id"]) is False, "повторное удаление не проходит"


def test_рабочая_конфигурация_берётся_только_у_подключённого_канала(org):
    """Выключенный канал не должен использоваться для отправки."""
    created = kb_repo.create_channel(
        org, "webchat", "Выключенный канал", is_active=False
    )
    assert kb_repo.get_channel_config(org, "webchat") is None or \
        kb_repo.get_channel_config(org, "webchat")["id"] != created["id"]
    kb_repo.delete_channel(org, created["id"])


# ---------------------------------------------------------------------------
# База знаний
# ---------------------------------------------------------------------------
def test_поиск_находит_ответ_на_живой_вопрос(org):
    """Клиент пишет «какой залог и во сколько заезд», ответы лежат отдельными записями."""
    hits = kb_repo.search_knowledge(org, "какой залог и во сколько заезд")
    assert hits, "должен найтись хотя бы один типовой ответ"
    text = " ".join(h["answer"].lower() for h in hits)
    assert "залог" in text or "заезд" in text


def test_поиск_работает_по_формам_слов(org):
    """Клиент пишет «а если отменю», в базе «Что если я хочу отменить бронь?»."""
    hits = kb_repo.search_knowledge(org, "а если отменю бронь")
    assert hits
    assert any("отмен" in h["question"].lower() for h in hits)


def test_короткие_слова_тоже_ищутся(org):
    """«можно с собакой» должно находить «Можно ли с животными?»."""
    hits = kb_repo.search_knowledge(org, "можно с собакой?")
    questions = [h["question"].lower() for h in hits]
    assert any("животн" in q for q in questions)


def test_черновики_не_попадают_в_поиск(org):
    """Запись без публикации не должна находиться, даже если подходит по словам."""
    draft = kb_repo.create_knowledge(org, "Проверочный черновик про единорога?",
                                     "Ответ про единорога.")
    kb_repo.update_knowledge(org, draft["id"], is_active=False)
    assert kb_repo.search_knowledge(org, "единорога") == []
    kb_repo.delete_knowledge(org, draft["id"])


def test_поиск_по_непонятному_вопросу_не_выдумывает(org):
    hits = kb_repo.search_knowledge(org, "квантовый телепорт")
    assert hits == [], "на незнакомый вопрос ответов быть не должно"


def test_создание_правка_и_удаление_записи(org):
    entry = kb_repo.create_knowledge(org, "Проверочный вопрос?", "Проверочный ответ.")
    assert entry["question"] == "Проверочный вопрос?"
    assert entry["published"] is True

    changed = kb_repo.update_knowledge(org, entry["id"], answer="Уточнённый ответ.")
    assert changed is not None
    assert changed["answer"] == "Уточнённый ответ."

    hidden = kb_repo.update_knowledge(org, entry["id"], is_active=False)
    assert hidden is not None
    assert hidden["published"] is False
    assert not any(
        h["id"] == entry["id"] for h in kb_repo.search_knowledge(org, "проверочный вопрос")
    ), "снятая с публикации запись не должна находиться поиском"

    assert kb_repo.delete_knowledge(org, entry["id"]) is True
    assert kb_repo.delete_knowledge(org, entry["id"]) is False


def test_снятые_с_публикации_не_попадают_в_список(org):
    active = kb_repo.list_knowledge(org, only_active=True)
    all_entries = kb_repo.list_knowledge(org, only_active=False)
    assert all(e["published"] for e in active)
    assert len(all_entries) >= len(active)
