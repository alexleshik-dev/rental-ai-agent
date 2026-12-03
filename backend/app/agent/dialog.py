"""Ядро диалога.

Принимает текст клиента, ведёт переписку с моделью, исполняет вызовы инструментов
и возвращает готовый ответ. Ничего не знает о канале: ему передают provider
и внешний идентификатор переписки.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from ..config import format_money
from ..llm import LlmClient, LlmError, parse_arguments
from ..models import StayingRequest
from ..repo import conversations as conv_repo
from ..repo import knowledge as kb_repo
from ..text import humanize
from ..tools import TOOL_SCHEMAS, ToolContext, run_tool

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 5
MAX_REPLY_CHARS = 3500


@dataclass
class TurnResult:
    reply: str
    conversation_id: UUID
    tool_calls: list[dict[str, Any]]
    used_fallback: bool = False
    error: str | None = None
    tokens: dict[str, Any] | None = None


def _system_prompt(instructions: str, greeting: str, today: str,
                   hints: list[str]) -> str:
    extra = ""
    if hints:
        extra = "\n\nДополнительные ограничения:\n" + "\n".join(f"- {h}" for h in hints)
    return (
        f"{instructions}\n\n"
        f"Сегодняшняя дата: {today}.\n"
        "Работа с датами: клиент называет день и месяц без года. Год подставляй сам: "
        "если такая дата в текущем году уже прошла, значит следующий год. "
        "Никогда не используй годы из своих знаний, только текущий или следующий.\n"
        f"Приветствие, если диалог только начинается: {greeting}\n\n"
        "Жёсткие правила:\n"
        "1. Объекты, цены, залоги и условия бери только из результатов инструментов. "
        "Никогда не называй вариант или сумму, которых инструмент не вернул.\n"
        "2. Как только известны даты заезда, даты выезда и число гостей, вызывай "
        "search_units и показывай найденные варианты. Город не обязателен: если клиент "
        "его не назвал, покажи варианты из разных городов и спроси, какой подходит. "
        "Не спрашивай город отдельным вопросом вместо подбора.\n"
        "3. Вопросы про залог, время заезда, правила, курение, животных, парковку, "
        "документы, отмену и возврат: сначала вызывай search_knowledge или unit_details, "
        "и отвечай по тому, что они вернули. Если ничего не вернули, скажи, что уточнишь "
        "у менеджера.\n"
        "4. Когда клиент согласился на конкретный вариант (говорит «беру», «оформляй», "
        "«подходит», «давайте»), сразу вызывай create_booking_request с названием этого "
        "варианта. Не спрашивай подтверждение дважды и не выдумывай требований, которых "
        "нет в правилах. Если для заявки чего-то не хватает, спроси только это.\n"
        "5. После создания заявки скажи клиенту, что она сохранена, назови квартиру, даты, "
        "число гостей и итоговую сумму, и предупреди: подтверждение и оплата через менеджера.\n"
        "6. Не обещай подтверждение брони и не принимай оплату.\n"
        "7. Если данных нет, честно скажи, что уточнишь у менеджера.\n"
        "8. Пиши живым языком, как живой человек в переписке. Никаких длинных тире, "
        "вместо них запятая или двоеточие. Коротко и по делу, без канцелярита. "
        "Никакой разметки: ни звёздочек, ни решёток, ни подчёркиваний. "
        "Сообщение читают как обычный текст в мессенджере, поэтому перечисляй "
        "пункты переносом строки и обычным дефисом в начале строки."
        f"{extra}"
    )


def _history_messages(org: UUID, conversation_id: UUID, limit: int) -> list[dict[str, Any]]:
    rows = conv_repo.history(org, conversation_id, limit=limit)
    out: list[dict[str, Any]] = []
    for m in rows:
        role = "assistant" if m.direction == "outbound" else "user"
        body = (m.body or "").strip()
        if body:
            out.append({"role": role, "content": body})
    return out


def _collect_hints(ctx: ToolContext) -> list[str]:
    """Подсказки модели по текущему запросу: чего не хватает, что уже найдено."""
    hints: list[str] = []
    lead = None
    try:
        from ..repo import leads as lead_repo
        lead = lead_repo.latest_lead_for_conversation(ctx.org, ctx.conversation_id)
    except Exception:  # noqa: BLE001
        lead = None

    if lead:
        req = StayingRequest.from_dict(
            json.loads(lead["request"]) if isinstance(lead.get("request"), str)
            else (lead.get("request") or {})
        )
        missing = req.missing()
        if missing:
            field_names = {
                "check_in": "дата заезда",
                "check_out": "дата выезда",
                "guests": "число гостей",
            }
            hints.append(
                "у клиента ещё не выяснено: "
                + ", ".join(field_names.get(m, m) for m in missing)
                + ". Спроси это, прежде чем подбирать"
            )
        if lead.get("booking_id"):
            hints.append(
                "по этому диалогу уже создана заявка. Не создавай вторую без явной просьбы клиента"
            )
    return hints


# ---------------------------------------------------------------------------
# Проверка ответа на выдуманные сущности
# ---------------------------------------------------------------------------
_NUMBER_RE = re.compile(r"(\d[\d\s]{2,})\s*(?:₽|руб)", re.IGNORECASE)


def _numbers_in_text(text: str) -> set[int]:
    """Числа, которые клиент сам назвал. Их не считаем выдуманными."""
    out: set[int] = set()
    for chunk in re.findall(r"\d[\d\s\u00a0]{2,}", text or ""):
        raw = chunk.replace(" ", "").replace("\u00a0", "")
        if raw.isdigit():
            value = int(raw)
            out.add(value)
            out.add(value * 100)  # клиент мог назвать рубли, а мы считаем копейки
    return out


def _verify_numbers(reply: str, allowed: set[int]) -> str | None:
    """Ищет в ответе суммы, которых нет среди известных.

    Известные это те, что вернули инструменты, и те, что назвал сам клиент.
    Возвращает найденную подозрительную сумму или None. Это не блокировка,
    а сигнал: в лог и в результат оборота.
    """
    for match in _NUMBER_RE.finditer(reply):
        raw = match.group(1).replace(" ", "").replace("\u00a0", "")
        if not raw.isdigit():
            continue
        value = int(raw)
        if value < 1000:
            continue  # мелкие числа это даты, время, проценты
        if value in allowed:
            continue
        return f"{value:,}".replace(",", " ")
    return None


_AMOUNT_RE = re.compile(r"(\d[\d\s\u00a0]{2,})\s*(?:₽|руб)", re.IGNORECASE)


def _amounts_in_result(result: str) -> set[int]:
    """Суммы в рублях, которые вернул инструмент. Их бот имеет право называть."""
    out: set[int] = set()
    for match in _AMOUNT_RE.finditer(result or ""):
        raw = match.group(1).replace(" ", "").replace("\u00a0", "")
        if raw.isdigit():
            out.add(int(raw))
    return out


def _known_totals(ctx: ToolContext) -> set[int]:
    """Суммы в рублях, которые бот имеет право называть.

    В базе всё в копейках, а клиенту бот пишет рубли, поэтому переводим.
    """
    totals: set[int] = set()
    for offer in ctx.last_offers:
        totals.add(offer.total_minor // 100)
        if offer.deposit_minor:
            totals.add(offer.deposit_minor // 100)
        # цена за ночь получается делением, и бот вправе её округлить:
        # 11 900 за 3 ночи это и 3 966 и 3 967. Иначе проверка ругается зря
        if offer.nights:
            per_night = offer.total_minor / offer.nights / 100
            totals.add(int(per_night))
            totals.add(round(per_night))
    return totals


def _totals_from_history(org: UUID, conversation_id: UUID) -> set[int]:
    """Суммы, которые бот уже называл клиенту раньше.

    Во втором ходе состояние прошлого хода недоступно: если бот повторит
    цену, показанную ранее, проверка без этого считала бы её выдумкой.
    """
    totals: set[int] = set()
    for message in conv_repo.history(org, conversation_id, limit=40):
        if message.direction == "outbound":
            totals |= _amounts_in_result(message.body or "")
    return totals


# ---------------------------------------------------------------------------
# Основной оборот диалога
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Проверки после ответа модели.
#
# Модель не всегда делает нужный шаг сама: может спросить город вместо подбора
# или принять «беру» за начало разговора. Эти проверки смотрят на состояние
# базы и, если шаг пропущен, выполняют его сами и просят модель пересказать
# клиенту уже готовый факт. Так ключевые шаги не зависят от настроения модели.
# ---------------------------------------------------------------------------
_AGREE_RE = re.compile(
    r"(беру|берём|берем|оформл\w*|забронир\w*|бронируем|подходит|"
    r"давай\w*|согласен|согласна|готов[аы]?\b|выбираю)",
    re.IGNORECASE,
)
_PHONE_RE = re.compile(r"\+?\d[\d\s\-()]{8,}\d")
_NAME_RE = re.compile(r"меня зовут\s+([А-ЯЁA-Z][\w\-]+)", re.IGNORECASE)
_QUESTION_RE = re.compile(
    r"(залог|заезд|выезд|время|правил|можно ли|курить|животн|дет|парков|"
    r"отмен|возврат|документ|паспорт|поздн|ранн|сколько)",
    re.IGNORECASE,
)


def _inject_tool_result(messages: list[dict[str, Any]], call_id: str, name: str,
                        args: dict[str, Any], result: str) -> None:
    """Добавляет в переписку вызов инструмента и его результат.

    Модель видит их как свои собственные действия, поэтому отвечает клиенту
    по реальным данным, а не придумывает.
    """
    messages.append({
        "role": "assistant",
        "content": "",
        "tool_calls": [{
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
        }],
    })
    messages.append({
        "role": "tool",
        "tool_call_id": call_id,
        "name": name,
        "content": result,
    })


def _stem(word: str) -> str:
    """Основа слова: «Студию» и «Студия» дают одно и то же."""
    return word.lower()[:5]


def _find_unit_in_text(offers: list[Any], text: str) -> Any | None:
    """Ищет среди показанных вариантов тот, который клиент назвал словами.

    Клиент пишет «беру Студию у Баумана», а в базе «Студия у Баумана»:
    форма слова меняется, поэтому сравниваем основы слов и выбираем вариант
    с наибольшим числом совпадений.
    """
    text_stems = {_stem(word) for word in re.findall(r"\w+", text.lower())}
    best = None
    best_score = 0
    for offer in offers:
        for candidate in (offer.unit_name, offer.property_name):
            words = [w for w in re.findall(r"\w+", (candidate or "").lower()) if len(w) >= 4]
            stems = {_stem(w) for w in words}
            if not stems:
                continue
            score = len(stems & text_stems)
            if score > best_score:
                best, best_score = offer, score
    return best


def _guest_from_text(text: str) -> tuple[str, str | None]:
    """Вытаскивает имя и телефон из сообщения клиента."""
    name = ""
    match = _NAME_RE.search(text)
    if match:
        name = match.group(1).strip()
    phone = None
    phone_match = _PHONE_RE.search(text)
    if phone_match:
        cleaned = re.sub(r"[^\d+]", "", phone_match.group(0))
        if len(re.sub(r"\D", "", cleaned)) >= 10:
            phone = cleaned
    return name, phone


def _offers_already_shown(org: UUID, conversation_id: UUID) -> bool:
    """Показывали ли клиенту варианты раньше в этой переписке.

    Состояние текущего хода между сообщениями не сохраняется, поэтому
    смотрим на саму переписку: если бот уже отправлял цены за ночь, значит
    подбор состоялся и повторять его не нужно.
    """
    for message in conv_repo.history(org, conversation_id, limit=40):
        if message.direction != "outbound":
            continue
        text = (message.body or "").lower()
        if "₽ за ночь" in text or "за ночь" in text:
            return True
    return False


def _guard_step(ctx: ToolContext, messages: list[dict[str, Any]], body: str,
                calls_log: list[dict[str, Any]], guard_no: int,
                allowed_numbers: set[int]) -> bool:
    """Проверяет, пропущен ли обязательный шаг. Возвращает True, если шаг сделан."""
    from ..repo import leads as lead_repo

    lead = lead_repo.latest_lead_for_conversation(ctx.org, ctx.conversation_id)
    req = StayingRequest.from_dict(
        json.loads(lead["request"]) if lead and isinstance(lead.get("request"), str)
        else (lead or {}).get("request") or {}
    )
    call_id = f"guard-{guard_no}"

    # 1. Даты и гости известны, но варианты клиенту ещё не показывали
    #
    # Проверяем по переписке, а не только по состоянию текущего хода: клиент
    # может написать «а какой залог?» вторым сообщением, и тогда подбор
    # заново перебил бы прямой ответ на его вопрос.
    #
    # Если клиент уже соглашается на вариант, подбор не нужен: сначала
    # оформляем заявку, иначе подбор перехватит ход и заявка не создастся.
    if (req.is_complete() and not ctx.last_offers
            and not _AGREE_RE.search(body or "")
            and not _offers_already_shown(ctx.org, ctx.conversation_id)):
        result = run_tool(ctx, "search_units", {})
        allowed_numbers |= _amounts_in_result(result)
        calls_log.append({"name": "search_units", "arguments": {},
                          "result_preview": result[:400], "by": "guard"})
        _inject_tool_result(messages, call_id, "search_units", {}, result)
        return True

    # 2. Клиент согласился на вариант, а заявки ещё нет
    if req.is_complete() and _AGREE_RE.search(body or ""):
        already = lead_repo.latest_lead_for_conversation(ctx.org, ctx.conversation_id)
        if not (already and already.get("booking_id")):
            # клиент называет вариант в другом сообщении, чем был подбор:
            # состояние прошлого хода недоступно, поэтому подбор повторяем,
            # чтобы было с чем сравнивать названное клиентом
            if not ctx.last_offers:
                refresh = run_tool(ctx, "search_units", {})
                allowed_numbers |= _amounts_in_result(refresh)
            offer = _find_unit_in_text(ctx.last_offers, body or "")
            if offer is not None:
                name, phone = _guest_from_text(body or "")
                args: dict[str, Any] = {"unit_name": offer.unit_name}
                if name:
                    args["guest_name"] = name
                if phone:
                    args["guest_phone"] = phone
                result = run_tool(ctx, "create_booking_request", args)
                allowed_numbers |= _amounts_in_result(result)
                calls_log.append({"name": "create_booking_request", "arguments": args,
                                  "result_preview": result[:400], "by": "guard"})
                _inject_tool_result(messages, call_id, "create_booking_request", args, result)
                return True

    # 3. Клиент задал вопрос про правила, а бот ответил без обращения к базе
    if _QUESTION_RE.search(body or ""):
        result = run_tool(ctx, "search_knowledge", {"query": body or ""})
        allowed_numbers |= _amounts_in_result(result)
        if '"found": 0' not in result:
            calls_log.append({"name": "search_knowledge", "arguments": {"query": body[:80]},
                              "result_preview": result[:400], "by": "guard"})
            _inject_tool_result(messages, call_id, "search_knowledge",
                                {"query": body[:80]}, result)
            return True

    return False


def handle_incoming(
    *,
    org: UUID,
    llm: LlmClient,
    provider: str,
    external_conversation_id: str,
    text: str,
    channel_account_id: UUID | None = None,
    history_limit: int = 20,
    today: str,
    external_message_id: str | None = None,
) -> TurnResult:
    """Обрабатывает входящее сообщение и возвращает ответ бота."""
    body = " ".join((text or "").split())
    if not body:
        raise ValueError("пустое сообщение")

    conversation_id = conv_repo.get_or_create_conversation(
        org, channel_account_id, provider, external_conversation_id
    )

    # защита от повторной обработки одного и того же входящего
    if external_message_id and conv_repo.is_duplicate_inbound(
        org, conversation_id, external_message_id
    ):
        log.info("повторное входящее %s, пропускаем", external_message_id)
        last = conv_repo.history(org, conversation_id, limit=1)
        return TurnResult(
            reply=last[0].body if last else "",
            conversation_id=conversation_id,
            tool_calls=[],
            used_fallback=True,
            error="duplicate_inbound",
        )

    conv_repo.save_message(
        org, conversation_id, "inbound", body,
        external_message_id=external_message_id,
    )

    try:
        today_date = date.fromisoformat(today)
    except ValueError:
        today_date = date.today()
    ctx = ToolContext(org=org, conversation_id=conversation_id,
                      provider=provider, today=today_date)

    settings = kb_repo.get_settings(org)
    if not settings.get("is_active", True):
        reply = "Сейчас приём сообщений приостановлен. Напишите нам позже."
        conv_repo.save_message(org, conversation_id, "outbound", reply)
        return TurnResult(reply=reply, conversation_id=conversation_id, tool_calls=[],
                          used_fallback=True, error="assistant_disabled")

    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": _system_prompt(
                settings.get("instructions") or "",
                settings.get("greeting") or "",
                today,
                _collect_hints(ctx),
            ),
        }
    ]
    messages.extend(_history_messages(org, conversation_id, history_limit))

    calls_log: list[dict[str, Any]] = []
    tokens: dict[str, Any] = {}
    # суммы из ответов инструментов: собираем по ходу, чтобы проверка ответа
    # знала все настоящие числа этого хода
    allowed_numbers: set[int] = set()
    tools = TOOL_SCHEMAS
    guard_no = 0
    guard_used = False
    text = body

    for round_no in range(MAX_TOOL_ROUNDS):
        try:
            reply = llm.chat(messages, tools=tools)
        except LlmError as exc:
            log.error("модель недоступна: %s", exc)
            # деградация: отвечаем по данным без модели
            fallback = _humanize(_fallback_reply(ctx))
            conv_repo.save_message(org, conversation_id, "outbound", fallback)
            return TurnResult(
                reply=fallback, conversation_id=conversation_id,
                tool_calls=calls_log, used_fallback=True, error=str(exc),
            )

        if reply.usage:
            tokens = reply.usage

        if not reply.tool_calls:
            # модель собралась ответить. Проверяем, не пропустила ли она
            # обязательный шаг: подбор вариантов, оформление заявки, ответ по базе
            if not guard_used:
                guard_no += 1
                if _guard_step(ctx, messages, text, calls_log, guard_no,
                               allowed_numbers):
                    guard_used = True
                    text = ""  # повторную проверку согласия не делаем
                    continue

            answer = reply.content or _fallback_reply(ctx)
            answer = _humanize(answer[:MAX_REPLY_CHARS])

            # разрешены суммы: из ответов инструментов, из контекста, из
            # прошлых ответов бота и названные клиентом
            allowed = (
                _numbers_in_text(body)
                | _known_totals(ctx)
                | allowed_numbers
                | _totals_from_history(org, conversation_id)
            )

            suspicious = _verify_numbers(answer, allowed)
            if suspicious:
                log.warning(
                    "в ответе есть сумма %s, которой нет среди посчитанных", suspicious
                )

            conv_repo.save_message(org, conversation_id, "outbound", answer)
            conv_repo.mark_conversation_updated(org, conversation_id)
            return TurnResult(
                reply=answer, conversation_id=conversation_id,
                tool_calls=calls_log, tokens=tokens,
            )

        # добавляем запрос модели с вызовами в историю
        messages.append({
            "role": "assistant",
            "content": reply.content or "",
            "tool_calls": [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.name, "arguments": c.arguments},
                }
                for c in reply.tool_calls
            ],
        })

        for call in reply.tool_calls:
            args = parse_arguments(call.arguments)
            result = run_tool(ctx, call.name, args)
            # суммы берём из полного ответа инструмента: в предпросмотре для
            # кабинета он обрезается, и часть сумм иначе терялась бы
            allowed_numbers |= _amounts_in_result(result)
            calls_log.append({
                "name": call.name,
                "arguments": args,
                "result_preview": result[:400],
            })
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "name": call.name,
                "content": result,
            })

    # модель зациклилась на вызовах: отдаём ответ по данным
    log.warning("превышено число оборотов инструментов, отвечаем по данным")
    answer = _humanize(_fallback_reply(ctx))
    conv_repo.save_message(org, conversation_id, "outbound", answer)
    return TurnResult(
        reply=answer, conversation_id=conversation_id,
        tool_calls=calls_log, used_fallback=True, error="tool_loop",
    )


def _humanize(text: str) -> str:
    """Приводит ответ бота к живому языку клиента.

    Чистка живёт в app.text: её же применяет кабинет к тому, что уже
    сохранено в базе, поэтому поведение везде одинаковое.
    """
    return humanize(text)


def _fallback_reply(ctx: ToolContext) -> str:
    """Ответ без модели: собираем из того, что уже есть в базе."""
    lead = None
    try:
        from ..repo import leads as lead_repo
        lead = lead_repo.latest_lead_for_conversation(ctx.org, ctx.conversation_id)
    except Exception:  # noqa: BLE001
        lead = None

    if not lead:
        return ("Здравствуйте! Подскажите, пожалуйста, даты заезда и выезда, "
                "сколько будет гостей и в каком городе ищете.")

    req = StayingRequest.from_dict(
        json.loads(lead["request"]) if isinstance(lead.get("request"), str)
        else (lead.get("request") or {})
    )
    missing = req.missing()
    if missing:
        names = {
            "check_in": "дату заезда",
            "check_out": "дату выезда",
            "guests": "число гостей",
        }
        return "Уточните, пожалуйста: " + ", ".join(names.get(m, m) for m in missing) + "."

    if req.check_in and req.check_out:
        result = None
        try:
            from ..repo import units as unit_repo
            result = unit_repo.search_units(ctx.org, req)
        except Exception:  # noqa: BLE001
            result = None

        if result and result.offers:
            ctx.last_offers = result.offers
            lines = ["Вот что свободно на ваши даты:"]
            for o in result.offers[:4]:
                lines.append(
                    f"• {o.property_name}, {o.unit_name}: {format_money(o.total_minor)} "
                    f"за {o.nights} ноч. ({format_money(o.price_per_night_minor)} в сутки)"
                )
            lines.append("Расскажите подробнее о любом варианте, и я оформлю заявку.")
            return "\n".join(lines)

        if result and result.reason:
            return f"На ваши даты: {result.reason}. Попробуем изменить даты или бюджет?"

    return ("Принял ваш запрос. Менеджер свяжется с вами и поможет с выбором.")
