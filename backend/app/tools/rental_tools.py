"""Инструменты, которые модель может вызывать.

Ключевое правило: модель не придумывает данные. Всё, что она называет клиенту
(варианты, цены, правила), приходит только из этих инструментов.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable
from uuid import UUID

from ..config import format_money
from ..db import fetch_all, fetch_one
from ..models import StayingRequest, UnitOffer
from ..repo import conversations as conv_repo
from ..repo import knowledge as kb_repo
from ..repo import leads as lead_repo
from ..repo import units as unit_repo

log = logging.getLogger(__name__)


class ToolError(Exception):
    """Ошибка исполнения инструмента. Возвращается модели как результат."""


@dataclass
class ToolContext:
    """Всё, что нужно инструментам: организация, диалог и сегодняшняя дата."""

    org: UUID
    conversation_id: UUID
    provider: str = "webchat"
    today: date | None = None
    last_offers: list[UnitOffer] = field(default_factory=list)
    offered_unit_ids: set[str] = field(default_factory=set)


# ---------------------------------------------------------------------------
# Схемы инструментов для модели
# ---------------------------------------------------------------------------
TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "save_request",
            "description": (
                "Сохранить или уточнить параметры запроса клиента. "
                "Вызывай, как только узнал даты, число гостей или город. "
                "Незаполненные поля не передавай."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "check_in": {"type": "string", "description": "дата заезда в формате YYYY-MM-DD"},
                    "check_out": {"type": "string", "description": "дата выезда в формате YYYY-MM-DD"},
                    "guests": {"type": "integer", "description": "число гостей"},
                    "city": {"type": "string", "description": "город"},
                    "max_price_per_night": {
                        "type": "integer",
                        "description": "максимальная цена за ночь в рублях",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_units",
            "description": (
                "Найти свободные варианты размещения по сохранённым параметрам запроса. "
                "Возвращает реальные объекты из базы с точной ценой. "
                "Перед вызовом убедись, что даты и число гостей известны."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "город, если клиент его назвал"},
                    "max_price_per_night": {
                        "type": "integer",
                        "description": "верхняя граница цены за ночь в рублях",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "unit_details",
            "description": (
                "Подробности по конкретному варианту: удобства, правила, время заезда, "
                "залог, доплаты. Вызывай, когда клиент спрашивает детали."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "unit_id": {"type": "string", "description": "идентификатор варианта из поиска"},
                    "unit_name": {"type": "string", "description": "название варианта, если клиент назвал его словами"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calc_price",
            "description": (
                "Посчитать точную стоимость проживания для варианта и конкретных дат. "
                "Возвращает сумму по ночам с разбивкой."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "unit_id": {"type": "string", "description": "идентификатор варианта"},
                    "unit_name": {"type": "string", "description": "название варианта, если клиент назвал его словами"},
                    "check_in": {"type": "string", "description": "дата заезда YYYY-MM-DD"},
                    "check_out": {"type": "string", "description": "дата выезда YYYY-MM-DD"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": (
                "Найти ответ на типовой вопрос: залог, заселение, животные, парковка, "
                "оплата, отмена, уборка, документы. Возвращает только подтверждённые ответы."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "вопрос клиента своими словами"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_booking_request",
            "description": (
                "Сохранить заявку на бронирование, когда клиент выбрал вариант и подтвердил. "
                "Не подтверждает бронь и не принимает оплату, только фиксирует заявку."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "unit_id": {"type": "string", "description": "выбранный вариант из поиска"},
                    "unit_name": {"type": "string", "description": "название выбранного варианта, если клиент назвал его словами"},
                    "guest_name": {"type": "string", "description": "имя гостя, если назвал"},
                    "guest_phone": {"type": "string", "description": "телефон, если назвал"},
                    "comment": {"type": "string", "description": "пожелания клиента"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_cities",
            "description": "Список городов, где есть объекты. Вызывай, если клиент не назвал город.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------
def _parse_date(value: str | None, today: date | None = None) -> date | None:
    if not value:
        return None
    text = str(value).strip()
    # модель может прислать с временем
    text = text.split("T")[0].split(" ")[0]
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None
    if today and parsed != today:
        # модель часто ставит год из обучающих данных: чиним это
        if parsed.year != today.year:
            try:
                parsed = parsed.replace(year=today.year)
            except ValueError:
                return parsed
        # дата в прошлом для такого же месяца и дня: значит имелся следующий год
        if parsed < today and (parsed.month, parsed.day) != (today.month, today.day):
            try:
                parsed = parsed.replace(year=today.year + 1)
            except ValueError:
                pass
    return parsed


def _resolve_unit(ctx: ToolContext, args: dict[str, Any]) -> UnitOffer | UUID:
    """Находит вариант по идентификатору или по названию.

    Клиент называет квартиру словами, поэтому поиск по названию обязателен.
    Возвращает либо показанный ранее оффер, либо UUID из базы.
    """
    raw_id = str(args.get("unit_id") or "").strip()
    raw_name = str(args.get("unit_name") or "").strip()

    if raw_id:
        for offer in ctx.last_offers:
            if str(offer.unit_id) == raw_id:
                return offer
        try:
            return UUID(raw_id)
        except ValueError:
            raw_name = raw_name or raw_id

    if not raw_name:
        raise ToolError("не передан ни идентификатор, ни название варианта")

    def stems(text: str) -> set[str]:
        return {w.lower()[:5] for w in re.findall(r"\w+", text) if len(w) >= 4}

    needle_stems = stems(raw_name)

    # сначала среди показанных в этом диалоге
    offer_best = None
    offer_score = 0
    for offer in ctx.last_offers:
        score = len(stems(f"{offer.property_name} {offer.unit_name}") & needle_stems)
        if score > offer_score:
            offer_best, offer_score = offer, score
    if offer_best is not None:
        return offer_best

    # затем по базе: ищем по вхождению основ слов в название
    needle = raw_name.lower()
    patterns = [f"%{stem}%" for stem in sorted(needle_stems)] or [f"%{needle}%"]
    where = " OR ".join(f"lower(u.name) LIKE %(p{i})s OR lower(p.name) LIKE %(p{i})s"
                        for i in range(len(patterns)))
    params: dict[str, Any] = {f"p{i}": pattern for i, pattern in enumerate(patterns)}
    params["org"] = ctx.org

    from ..db import fetch_all
    rows = fetch_all(
        f"""
        SELECT u.id, u.name AS unit_name, p.name AS property_name
        FROM rental_units u
        JOIN rental_properties p
          ON p.organization_id = u.organization_id AND p.id = u.property_id
        WHERE u.status = 'active' AND p.status = 'active'
          AND u.organization_id = %(org)s
          AND ({where})
        ORDER BY u.base_price_minor
        LIMIT 5
        """,
        params,
    )
    if not rows:
        raise ToolError(
            f"вариант «{raw_name}» не найден. Сначала подбери варианты и назови клиенту точные названия"
        )
    if len(rows) > 1:
        exact = [r for r in rows if r["unit_name"].lower() == needle]
        if len(exact) != 1:
            names = "; ".join(f"{r['property_name']}: {r['unit_name']}" for r in rows)
            raise ToolError(f"под название «{raw_name}» подходит несколько вариантов: {names}. Уточни у клиента")
        rows = exact
    return rows[0]["id"]


def _lead_request(ctx: ToolContext) -> dict[str, Any]:
    lead = lead_repo.latest_lead_for_conversation(ctx.org, ctx.conversation_id)
    if not lead:
        return {}
    raw = lead.get("request")
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}
    return raw or {}


def _current_request(ctx: ToolContext) -> StayingRequest:
    return StayingRequest.from_dict(_lead_request(ctx))


def _save_request(ctx: ToolContext, req: StayingRequest) -> None:
    lead = lead_repo.latest_lead_for_conversation(ctx.org, ctx.conversation_id)
    data = req.to_dict()
    if lead:
        lead_repo.update_lead_request(ctx.org, lead["id"], data)
    else:
        lead_repo.create_lead(
            ctx.org, ctx.conversation_id, None, data, status="new"
        )


def offer_to_dict(offer: UnitOffer, short: bool = False) -> dict[str, Any]:
    base: dict[str, Any] = {
        "unit_id": str(offer.unit_id),
        "property": offer.property_name,
        "unit": offer.unit_name,
        "city": offer.city,
        "guests_max": offer.capacity,
        "nights": offer.nights,
        "total": format_money(offer.total_minor),
        "per_night": format_money(offer.price_per_night_minor),
    }
    if short:
        return base
    base.update({
        "address": offer.address,
        "metro": offer.metro,
        "description": offer.description,
        "amenities": offer.amenities,
        "house_rules": offer.house_rules,
        "surcharge_conditions": offer.surcharge_conditions,
        "deposit": format_money(offer.deposit_minor) if offer.deposit_minor else "без залога",
        "check_in_from": offer.check_in_time_start,
        "check_out_until": offer.check_out_time_end,
        "min_stay_nights": offer.minimum_stay_nights,
        "price_by_night": [
            {"date": b["date"], "price": format_money(b["price_minor"])}
            for b in offer.price_breakdown
        ],
    })
    return base


# ---------------------------------------------------------------------------
# Реализация инструментов
# ---------------------------------------------------------------------------
def tool_save_request(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    req = _current_request(ctx)

    ci = _parse_date(args.get("check_in"), ctx.today)
    co = _parse_date(args.get("check_out"), ctx.today)
    if ci:
        req.check_in = ci
    if co:
        req.check_out = co
    if isinstance(args.get("guests"), (int, float)) and args["guests"]:
        req.guests = int(args["guests"])
    if args.get("city"):
        req.city = str(args["city"]).strip()
    price = args.get("max_price_per_night")
    if isinstance(price, (int, float)) and price:
        req.max_price_minor = int(price) * 100

    if req.check_in and req.check_out and req.check_out <= req.check_in:
        raise ToolError("дата выезда должна быть позже даты заезда")

    _save_request(ctx, req)

    return {
        "saved": req.to_dict(),
        "missing": req.missing(),
        "ready_to_search": req.is_complete(),
    }


def tool_search_units(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    req = _current_request(ctx)

    if isinstance(args.get("max_price_per_night"), (int, float)) and args["max_price_per_night"]:
        req.max_price_minor = int(args["max_price_per_night"]) * 100
    if args.get("city"):
        req.city = str(args["city"]).strip()

    if not req.check_in or not req.check_out:
        raise ToolError("не хватает дат: спроси у клиента даты заезда и выезда")
    if not req.guests:
        raise ToolError("не хватает числа гостей: спроси у клиента")

    _save_request(ctx, req)

    result = unit_repo.search_units(ctx.org, req)
    ctx.last_offers = result.offers
    ctx.offered_unit_ids = {str(o.unit_id) for o in result.offers}

    if not result.offers:
        return {
            "found": 0,
            "message": result.reason or "ничего не найдено",
            "available_before_filters": result.total_available_before_filter,
            "hint": "предложи изменить даты, бюджет или город",
        }

    return {
        "found": len(result.offers),
        "offers": [offer_to_dict(o, short=True) for o in result.offers],
    }


def tool_unit_details(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    resolved = _resolve_unit(ctx, args)
    if isinstance(resolved, UnitOffer):
        # вариант уже найден поиском: отдаём те же поля, что и путь через базу,
        # чтобы модель не путалась в названиях ключей
        out = offer_to_dict(resolved)
        out["total_for_dates"] = out["total"]
        return out
    unit_id = resolved
    raw_id = str(unit_id)

    row = unit_repo.get_unit_details(ctx.org, unit_id)
    if not row:
        raise ToolError("такой вариант не найден")

    req = _current_request(ctx)
    out: dict[str, Any] = {
        "unit_id": str(row["unit_id"]),
        "property": row["property_name"],
        "unit": row["unit_name"],
        "city": row["city"],
        "address": row["address"],
        "metro": row["metro"],
        "description": row["description"],
        "guests_max": row["capacity"],
        "amenities": list(row["amenities"] or []),
        "house_rules": row["house_rules"],
        "surcharge_conditions": row["surcharge_conditions"],
        "deposit": format_money(row["deposit_minor"]) if row["deposit_minor"] else "без залога",
        "check_in_from": row["check_in_time_start"],
        "check_out_until": row["check_out_time_end"],
        "min_stay_nights": row["minimum_stay_nights"],
        "base_price": format_money(row["base_price_minor"]),
    }

    # если даты известны, даём точную стоимость
    if req.check_in and req.check_out:
        single = unit_repo.search_units(
            ctx.org,
            StayingRequest(
                check_in=req.check_in, check_out=req.check_out,
                guests=req.guests or 1, city=row["city"],
            ),
            limit=50,
        )
        for o in single.offers:
            if str(o.unit_id) == raw_id:
                out["total_for_dates"] = format_money(o.total_minor)
                out["per_night"] = format_money(o.price_per_night_minor)
                out["nights"] = o.nights
                break
        else:
            out["availability_note"] = "на запрошенные даты этот вариант занят"

    return out


def tool_calc_price(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    resolved = _resolve_unit(ctx, args)
    unit_id = resolved.unit_id if isinstance(resolved, UnitOffer) else resolved
    raw_id = str(unit_id)

    req = _current_request(ctx)
    ci = _parse_date(args.get("check_in"), ctx.today) or req.check_in
    co = _parse_date(args.get("check_out"), ctx.today) or req.check_out
    if not ci or not co:
        raise ToolError("для расчёта нужны даты заезда и выезда")

    result = unit_repo.search_units(
        ctx.org,
        StayingRequest(check_in=ci, check_out=co, guests=req.guests or 1),
        limit=50,
    )
    for offer in result.offers:
        if offer.unit_id == unit_id:
            return {
                "unit_id": raw_id,
                "nights": offer.nights,
                "total": format_money(offer.total_minor),
                "per_night": format_money(offer.price_per_night_minor),
                "by_night": [
                    {"date": b["date"], "price": format_money(b["price_minor"]), "rule": b["source"]}
                    for b in offer.price_breakdown
                ],
                "deposit": format_money(offer.deposit_minor) if offer.deposit_minor else "без залога",
            }

    raise ToolError("на эти даты вариант недоступен, посмотри свободные через search_units")


def tool_search_knowledge(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or "").strip()
    if not query:
        raise ToolError("не передан вопрос")

    hits = kb_repo.search_knowledge(ctx.org, query)
    if not hits:
        return {
            "found": 0,
            "message": "в базе знаний нет ответа на этот вопрос",
            "hint": "скажи клиенту, что уточнишь у менеджера, не выдумывай ответ",
        }
    return {
        "found": len(hits),
        "answers": [{"question": h["question"], "answer": h["answer"]} for h in hits],
    }


def tool_create_booking_request(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    req = _current_request(ctx)
    if not req.is_complete():
        raise ToolError("не хватает данных для заявки: " + ", ".join(req.missing()))

    # вторая заявка в том же диалоге не создаётся: клиент мог повторить «беру»
    existing = lead_repo.latest_lead_for_conversation(ctx.org, ctx.conversation_id)
    if existing and existing.get("booking_id"):
        return {
            "already_exists": True,
            "lead_id": str(existing["id"]),
            "booking_id": str(existing["booking_id"]),
            "message": "по этому диалогу заявка уже создана",
            "hint": "скажи клиенту, что заявка уже принята, и позови менеджера",
        }

    resolved = _resolve_unit(ctx, args)
    unit_id = resolved.unit_id if isinstance(resolved, UnitOffer) else resolved

    # повторный поиск: проверяем, что вариант всё ещё свободен и берём точную цену
    result = unit_repo.search_units(ctx.org, req, limit=50)
    offer = next((o for o in result.offers if o.unit_id == unit_id), None)
    if offer is None:
        raise ToolError("этот вариант уже недоступен на выбранные даты")

    guest_name = str(args.get("guest_name") or "").strip()
    guest_phone = str(args.get("guest_phone") or "").strip() or None
    comment = str(args.get("comment") or "").strip()

    guest_id = conv_repo.get_or_create_guest(
        ctx.org, display_name=guest_name or "Гость", phone=guest_phone
    )

    booking_id = lead_repo.create_booking(
        org=ctx.org,
        unit_id=unit_id,
        guest_id=guest_id,
        check_in=req.check_in.isoformat(),  # type: ignore[union-attr]
        check_out=req.check_out.isoformat(),  # type: ignore[union-attr]
        total_minor=offer.total_minor,
        deposit_minor=offer.deposit_minor or 0,
        source=ctx.provider,
    )

    # привязываем гостя к переписке
    from ..db import execute
    execute(
        """
        UPDATE conversations SET guest_id=%s, updated_at=now()
        WHERE organization_id=%s AND id=%s
        """,
        (guest_id, ctx.org, ctx.conversation_id),
    )

    lead = lead_repo.latest_lead_for_conversation(ctx.org, ctx.conversation_id)
    if lead:
        lead_id = lead["id"]
        lead_repo.set_lead_guest(ctx.org, lead_id, guest_id)
        lead_repo.attach_booking_to_lead(ctx.org, lead_id, booking_id, status="ready_to_pay")
        lead_repo.update_lead_request(ctx.org, lead_id, req.to_dict())
    else:
        lead_id = lead_repo.create_lead(
            ctx.org, ctx.conversation_id, guest_id, req.to_dict(), status="ready_to_pay"
        )
        lead_repo.attach_booking_to_lead(ctx.org, lead_id, booking_id, status="ready_to_pay")

    return {
        "saved": True,
        "lead_id": str(lead_id),
        "booking_id": str(booking_id),
        "unit": offer.property_name + ", " + offer.unit_name,
        "check_in": req.check_in.isoformat() if req.check_in else None,
        "check_out": req.check_out.isoformat() if req.check_out else None,
        "guests": req.guests,
        "total": format_money(offer.total_minor),
        "deposit": format_money(offer.deposit_minor) if offer.deposit_minor else "без залога",
        "comment": comment or None,
        "note": "заявка сохранена, подтверждение и оплата вне рамок бота",
    }


def tool_list_cities(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {"cities": unit_repo.list_cities(ctx.org)}


# ---------------------------------------------------------------------------
# Реестр
# ---------------------------------------------------------------------------
HANDLERS: dict[str, Callable[[ToolContext, dict[str, Any]], dict[str, Any]]] = {
    "save_request": tool_save_request,
    "search_units": tool_search_units,
    "unit_details": tool_unit_details,
    "calc_price": tool_calc_price,
    "search_knowledge": tool_search_knowledge,
    "create_booking_request": tool_create_booking_request,
    "list_cities": tool_list_cities,
}


def run_tool(ctx: ToolContext, name: str, args: dict[str, Any]) -> str:
    """Исполняет инструмент и возвращает результат строкой для модели."""
    handler = HANDLERS.get(name)
    if handler is None:
        return json.dumps(
            {"error": f"инструмент {name} не существует"},
            ensure_ascii=False,
        )
    try:
        result = handler(ctx, args or {})
        return json.dumps(result, ensure_ascii=False, default=str)
    except ToolError as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        log.exception("ошибка инструмента %s", name)
        return json.dumps(
            {"error": f"внутренняя ошибка инструмента {name}: {type(exc).__name__}"},
            ensure_ascii=False,
        )
