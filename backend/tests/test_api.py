"""Проверка всех маршрутов API кабинета на настоящем сервере.

Каждый маршрут вызывается по-настоящему, через HTTP. Так ловятся ошибки,
которые не видны в тестах отдельных функций: неверные имена полей,
несогласованные ответы, падение на пустых данных.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote
from uuid import UUID, uuid4

import pytest

from app.config import Settings
from app.db import init_pool
from app.main import build_server


@pytest.fixture(scope="module")
def server(database_url: str):
    """Поднимает сервер на свободном порту на время тестов."""
    from app.db import close_pool

    close_pool()
    init_pool(database_url, min_size=1, max_size=3)

    settings = Settings.from_env()
    settings = Settings(
        database_url=database_url,
        organization_id=settings.organization_id,
        app_port=18099,
        llm=settings.llm,
        telegram=settings.telegram,
        history_limit=settings.history_limit,
        log_level="WARNING",
    )
    httpd = build_server(settings)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.6)
    yield "http://127.0.0.1:18099"
    httpd.shutdown()
    httpd.server_close()


def call(base: str, path: str, method: str = "GET", body: dict | None = None):
    request = urllib.request.Request(base + quote(path, safe="/?=&"), method=method)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, data=data, timeout=30) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw}


GET_ROUTES = [
    "/api/health",
    "/api/dashboard",
    "/api/settings",
    "/api/channels",
    "/api/conversations",
    "/api/leads",
    "/api/knowledge",
    "/api/properties",
    "/api/units",
]


@pytest.mark.parametrize("path", GET_ROUTES)
def test_маршрут_отвечает_без_ошибок(server, path):
    status, data = call(server, path)
    assert status == 200, f"{path} вернул {status}: {data}"
    assert "error" not in data, f"{path} вернул ошибку: {data.get('message')}"


def test_карточка_заявки_отдаёт_переписку(server, database_url):
    """Здесь раньше падало обращение к несуществующему полю времени.

    Заявку создаём сами: тест не должен зависеть от порядка других тестов.
    """
    import psycopg

    from app.repo import conversations as conv_repo
    from app.repo import leads as lead_repo
    from app.tools import ToolContext, run_tool
    from datetime import date
    from uuid import uuid4

    org = UUID("11111111-1111-1111-1111-111111111111")
    conv_id = conv_repo.get_or_create_conversation(org, None, "webchat", f"api-{uuid4()}")
    conv_repo.save_message(org, conv_id, "inbound", "Здравствуйте, нужна квартира")

    ctx = ToolContext(org=org, conversation_id=conv_id, provider="webchat",
                      today=date(2026, 10, 16))
    run_tool(ctx, "save_request", {
        "check_in": "2027-03-05", "check_out": "2027-03-08", "guests": 2,
    })
    found = json.loads(run_tool(ctx, "search_units", {}))
    assert found["found"] > 0
    created = json.loads(run_tool(ctx, "create_booking_request", {
        "unit_name": found["offers"][0]["unit"],
    }))
    assert created.get("saved") is True, created
    lead_id = created["lead_id"]

    status, data = call(server, f"/api/leads/{lead_id}")
    assert status == 200, f"карточка заявки вернула {status}: {data}"
    assert "lead" in data
    for message in data["lead"].get("messages", []):
        assert message["direction"] in {"inbound", "outbound"}
        assert "body" in message
        assert "created_at" in message, "у сообщения должна быть метка времени"


def test_карточка_переписки_отдаёт_время_сообщений(server, database_url):
    import psycopg

    org = "11111111-1111-1111-1111-111111111111"
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            "SELECT id FROM conversations WHERE organization_id=%s LIMIT 1", (org,)
        ).fetchone()
    if row is None:
        pytest.skip("переписок нет")

    status, data = call(server, f"/api/conversations/{row[0]}")
    assert status == 200, f"карточка переписки вернула {status}: {data}"
    assert "messages" in data
    for message in data["messages"]:
        assert message["created_at"], "у сообщения должна быть метка времени"


def test_неизвестный_маршрут_даёт_понятный_ответ(server):
    status, data = call(server, "/api/такого-нет")
    assert status == 404
    assert data["error"] == "not_found"


def test_неверный_метод_отклоняется(server):
    status, data = call(server, "/api/health", method="DELETE")
    assert status == 405
    assert data["error"] == "method_not_allowed"


def test_некорректный_идентификатор_отклоняется(server):
    status, data = call(server, "/api/leads/не-идентификатор")
    assert status == 400
    assert data["error"] == "bad_param"


def test_настройки_сохраняются_через_api(server):
    before_status, before = call(server, "/api/settings")
    assert before_status == 200

    status, updated = call(
        server, "/api/settings", method="PATCH",
        body={"instructions": "Инструкция через API", "greeting": "Привет!"},
    )
    assert status == 200, f"не удалось сохранить: {updated}"
    assert updated["instructions"] == "Инструкция через API"

    # возвращаем прежнее значение, чтобы не мешать демонстрации
    call(server, "/api/settings", method="PATCH",
         body={"instructions": before["instructions"], "greeting": before["greeting"]})


def test_вебчат_отвечает_и_отдаёт_инструменты(server):
    """Полный путь обработки: сообщение проходит до сохранения в базу."""
    status, data = call(
        server, "/api/webchat/messages", method="POST",
        body={"conversation_id": "api-test-1", "text": "Здравствуйте, есть квартиры?"},
    )
    assert status == 200, f"вебчат вернул {status}: {data}"
    assert "reply" in data
    assert "conversation_id" in data
    # история должна подтягиваться тем же идентификатором
    status, history = call(server, "/api/webchat/messages?conversation_id=api-test-1")
    assert status == 200
    assert len(history["messages"]) >= 2


def test_вебхук_телеграма_отвечает_понятно_при_ненастроенном_канале(server):
    """Канал без токена: сервер отвечает понятным отказом, а не 500."""
    payload = {
        "update_id": 1,
        "message": {
            "message_id": 555,
            "chat": {"id": 777000111},
            "from": {"first_name": "Проверка"},
            "text": "Здравствуйте, нужна квартира",
        },
    }
    status, data = call(server, "/webhooks/telegram", method="POST", body=payload)
    assert status == 503, f"ожидался понятный отказ, получено {status}: {data}"
    assert data["error"] == "channel_unavailable"
    assert "токен" in data["message"].lower() or "телеграм" in data["message"].lower()


@pytest.fixture
def telegram_channel(database_url):
    """Включает телеграм-канал с тестовым токеном на время теста.

    Токен настоящий не нужен: проверяется приём и обработка сообщения,
    а отправка в телеграм с тестовым токеном просто не удаётся.
    """
    import psycopg

    org = UUID("11111111-1111-1111-1111-111111111111")
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(
            "UPDATE channel_accounts SET status='connected' "
            "WHERE organization_id=%s AND provider='telegram'",
            (org,),
        )
        conn.execute(
            """
            INSERT INTO channel_secrets
                (organization_id, channel_account_id, bot_token, updated_at)
            SELECT %s, id, '123456:TEST-TOKEN', now()
            FROM channel_accounts
            WHERE organization_id=%s AND provider='telegram'
            ON CONFLICT (organization_id, channel_account_id) DO UPDATE
            SET bot_token='123456:TEST-TOKEN', updated_at=now()
            """,
            (org, org),
        )
    yield org
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("DELETE FROM channel_secrets WHERE organization_id=%s", (org,))
        conn.execute(
            "UPDATE channel_accounts SET status='disabled' "
            "WHERE organization_id=%s AND provider='telegram'",
            (org,),
        )


def test_вебхук_телеграма_с_настроенным_каналом(server, telegram_channel):
    """Канал с токеном: бот принимает сообщение и отвечает."""
    org = telegram_channel
    payload = {
        "update_id": 3,
        "message": {
            "message_id": 557,
            "chat": {"id": 777000333},
            "from": {"first_name": "Проверка"},
            "text": "Здравствуйте, нужна квартира на выходные",
        },
    }
    status, data = call(server, "/webhooks/telegram", method="POST", body=payload)
    assert status == 200, f"вебхук вернул {status}: {data}"
    assert data["ok"] is True
    assert data["reply"], "бот должен ответить"
    # отправка в настоящий телеграм не удастся с тестовым токеном,
    # важно что сообщение обработано и статус доставки проставлен
    assert data["delivered"] in {True, False}
    assert data["conversation_id"]

    # повторный тот же update не должен обрабатываться дважды
    status, again = call(server, "/webhooks/telegram", method="POST", body=payload)
    assert status == 200
    assert again.get("skipped") is True, "повторный update пропускается"


def test_вебхук_игнорирует_не_текстовые_сообщения(server, telegram_channel):
    """Стикеры и картинки не должны приводить к ответу."""
    payload = {
        "update_id": 2,
        "message": {"message_id": 556, "chat": {"id": 777000222},
                    "sticker": {"file_id": "x"}},
    }
    status, data = call(server, "/webhooks/telegram", method="POST", body=payload)
    assert status == 200
    assert data.get("skipped") is True


def test_неизвестный_провайдер_вебхука_отклоняется(server):
    status, data = call(server, "/webhooks/вацап", method="POST", body={})
    assert status in {400, 404, 503}
    assert "error" in data


def test_карточка_заявки_отдаёт_связанные_данные(server, database_url):
    """Карточка в кабинете ждёт гостя, объект, даты и сумму.

    Раньше заявка отдавалась одной строкой таблицы, и все поля карточки
    были пустыми, хотя в списке заявок данные показывались.
    """
    from datetime import date

    from app.repo import conversations as conv_repo
    from app.tools import ToolContext, run_tool

    org = UUID("11111111-1111-1111-1111-111111111111")
    conv = conv_repo.get_or_create_conversation(org, None, "webchat", f"api-{uuid4()}")
    ctx = ToolContext(org=org, conversation_id=conv, provider="webchat",
                      today=date(2026, 10, 16))

    run_tool(ctx, "save_request", {
        "check_in": "2026-12-18", "check_out": "2026-12-21", "guests": 2,
    })
    found = json.loads(run_tool(ctx, "search_units", {}))
    assert found["found"] > 0
    created = json.loads(run_tool(ctx, "create_booking_request", {
        "unit_name": found["offers"][0]["unit"],
        "guest_name": "Проверка Карточки",
        "guest_phone": "+79001234567",
    }))
    assert created.get("saved") is True, created

    status, data = call(server, f"/api/leads/{created['lead_id']}")
    assert status == 200, data
    lead = data["lead"]

    # всё, что показывает карточка, должно прийти непустым
    assert lead["guest_name"] == "Проверка Карточки"
    assert lead["unit_name"] == found["offers"][0]["unit"]
    assert lead["property_name"]
    assert lead["city"]
    assert lead["check_in"] and lead["check_out"]
    assert lead["total_minor"] > 0
    assert lead["total_display"], "сумма для показа должна быть отформатирована"
    assert lead["booking_status"]


def test_разметка_чистится_при_показе_старых_сообщений(server, database_url):
    """В базе лежат ответы, записанные до того, как бот перестал писать
    разметкой. Кабинет должен показывать их читаемо, а не со звёздочками.
    """
    from app.repo import conversations as conv_repo

    org = UUID("11111111-1111-1111-1111-111111111111")
    conv = conv_repo.get_or_create_conversation(org, None, "webchat", f"md-{uuid4()}")
    conv_repo.save_message(
        org, conv, "outbound",
        "**Студия на Невском**\n## Условия\n`залог` 5 000 ₽, __тишина__ после 23:00",
    )

    status, data = call(server, f"/api/conversations/{conv}")
    assert status == 200, data
    body = data["messages"][-1]["body"]

    assert "**" not in body, body
    assert "##" not in body, body
    assert "`" not in body, body
    assert "__" not in body, body
    assert "Студия на Невском" in body
    assert "залог" in body

    # и в списке переписок превью тоже без разметки
    status, listing = call(server, "/api/conversations?limit=100")
    assert status == 200
    previews = [c.get("last_message") or "" for c in listing["conversations"]]
    assert not any("**" in p for p in previews), previews


def test_название_модели_и_провайдер_наружу_не_уходят(server, database_url):
    """Клиенту незачем видеть, какая модель и какой провайдер используются:
    это техническая деталь, а не часть продукта. Проверяем ответы кабинета
    и служебную проверку целиком, а не только поля, которые мы помним.
    """
    import json

    forbidden = {"model", "provider", "base_url", "llm_base_url", "api_key"}

    for path in ("/api/health", "/api/settings"):
        status, data = call(server, path)
        assert status == 200, (path, data)

        keys = set(data.keys())
        leaked = keys & forbidden
        assert not leaked, f"{path} отдаёт наружу {leaked}"

        raw = json.dumps(data, ensure_ascii=False).lower()
        for word in ("deepseek", "cheapvibecode", "openai", "anthropic", "sk-"):
            assert word not in raw, f"{path} содержит {word}"

    # при этом кабинет должен понимать, что модель подключена
    status, data = call(server, "/api/settings")
    assert "model_configured" in data


def test_в_переписке_видна_заявка_со_всеми_полями(server, database_url):
    """В кабинете должно быть видно, какой результат обращения сохранил бот.

    Блок заявки в карточке переписки показывал пустые значения: заявка
    отдавалась сырой строкой таблицы, без объекта, города, дат и суммы.
    """
    from datetime import date
    from uuid import uuid4

    from app.repo import conversations as conv_repo
    from app.tools import ToolContext, run_tool

    org = UUID("11111111-1111-1111-1111-111111111111")
    conv_id = conv_repo.get_or_create_conversation(org, None, "webchat", f"api-{uuid4()}")
    conv_repo.save_message(org, conv_id, "inbound", "Нужна квартира с 5 по 8 марта")

    ctx = ToolContext(org=org, conversation_id=conv_id, provider="webchat",
                      today=date(2026, 10, 16))
    run_tool(ctx, "save_request", {
        "check_in": "2027-03-05", "check_out": "2027-03-08", "guests": 2,
    })
    found = json.loads(run_tool(ctx, "search_units", {}))
    assert found["found"] > 0, found
    created = json.loads(run_tool(ctx, "create_booking_request", {
        "unit_name": found["offers"][0]["unit"],
    }))
    assert created.get("saved") is True, created

    status, data = call(server, f"/api/conversations/{conv_id}")
    assert status == 200, (status, data)

    lead = data.get("lead")
    assert lead, "переписка должна отдавать заявку"
    for field in ("unit_name", "city", "check_in", "check_out", "total_display"):
        assert lead.get(field), f"в блоке заявки пустое поле {field}: {lead}"
