"""Маршруты API: кабинет, вебхуки каналов, веб-чат.

Единая точка входа для всех маршрутов приложения.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from http import HTTPStatus
from typing import Any
from uuid import UUID

from ..agent import handle_incoming
from ..channels import SUPPORTED_PROVIDERS, build_channel
from ..config import Settings, format_money
from ..llm import LlmClient
from ..text import humanize
from ..repo import conversations as conv_repo
from ..repo import knowledge as kb_repo
from ..repo import leads as lead_repo
from ..repo import units as unit_repo
from .http_utils import ApiError, Request, Router, json_response, parse_uuid

log = logging.getLogger(__name__)


class Api:
    """Держит настройки, модель и маршруты."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.llm = LlmClient(settings.llm)
        self.org = settings.organization_id
        self.router = Router()
        self._register()

    # ------------------------------------------------------------------ маршруты
    def _register(self) -> None:
        r = self.router
        r.get("/api/health", self.health)
        r.get("/api/dashboard", self.dashboard)

        r.get("/api/settings", self.get_settings)
        r.patch("/api/settings", self.update_settings)

        r.get("/api/channels", self.list_channels)
        r.post("/api/channels", self.create_channel)
        r.patch("/api/channels/{channel_id}", self.update_channel)
        r.delete("/api/channels/{channel_id}", self.delete_channel)

        r.get("/api/conversations", self.list_conversations)
        r.get("/api/conversations/{conversation_id}", self.get_conversation)

        r.get("/api/leads", self.list_leads)
        r.get("/api/leads/{lead_id}", self.get_lead)

        r.get("/api/knowledge", self.list_knowledge)
        r.post("/api/knowledge", self.create_knowledge)
        r.patch("/api/knowledge/{entry_id}", self.update_knowledge)
        r.delete("/api/knowledge/{entry_id}", self.delete_knowledge)

        r.get("/api/properties", self.list_properties)
        r.get("/api/units", self.list_units)

        # демо-чат: тот же путь, что и настоящий канал
        r.post("/api/webchat/messages", self.webchat_send)
        r.get("/api/webchat/messages", self.webchat_poll)

        # вебхуки
        r.post("/webhooks/{provider}", self.webhook)

    # ------------------------------------------------------------------ служебные
    def _today(self) -> str:
        return date.today().isoformat()

    def health(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        return json_response({
            "status": "ok",
            "llm_configured": self.llm.available,
            "organization_id": str(self.org),
            "today": self._today(),
        })

    def dashboard(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        return json_response({
            "counters": lead_repo.lead_counters(self.org),
            "conversations": conv_repo.count_conversations(self.org),
            "messages_in": conv_repo.count_messages(self.org, "inbound"),
            "messages_out": conv_repo.count_messages(self.org, "outbound"),
            "unanswered": conv_repo.count_unanswered(self.org),
            "channels": kb_repo.list_channels(self.org),
            "recent_leads": lead_repo.list_leads(self.org, limit=8),
            "recent_conversations": conv_repo.list_conversations(self.org, limit=8),
        })

    # ------------------------------------------------------------------ настройки
    def get_settings(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        settings = kb_repo.get_settings(self.org)
        return json_response({
            "instructions": settings.get("instructions") or "",
            "greeting": settings.get("greeting") or "",
            "is_active": settings.get("is_active", True),
            "updated_at": settings.get("updated_at"),
            # Название модели и адрес провайдера наружу не отдаём: кабинету они
            # не нужны, а клиенту ни о чём не говорят. Ему важно знать, что
            # языковая модель подключена.
            "model_configured": self.llm.available,
        })

    def update_settings(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        body = req.json()
        row = kb_repo.update_settings(
            self.org,
            instructions=body.get("instructions"),
            greeting=body.get("greeting"),
            is_active=body.get("is_active"),
        )
        return json_response({
            "instructions": row.get("instructions") or "",
            "greeting": row.get("greeting") or "",
            "is_active": row.get("is_active", True),
            "updated_at": row.get("updated_at"),
            "model_configured": self.llm.available,
        })

    # ------------------------------------------------------------------ каналы
    def list_channels(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        rows = kb_repo.list_channels(self.org)
        for row in rows:
            row.pop("bot_token", None)  # токен наружу не отдаём
            row["configured"] = row["provider"] in SUPPORTED_PROVIDERS
        return json_response({
            "channels": rows,
            "supported": list(SUPPORTED_PROVIDERS),
            "webhook_base": "/webhooks",
        })

    def create_channel(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        body = req.json()
        provider = (body.get("provider") or "").strip()
        if not provider:
            raise ApiError(HTTPStatus.BAD_REQUEST, "не указан провайдер", "missing_field")
        if provider not in SUPPORTED_PROVIDERS:
            raise ApiError(
                HTTPStatus.BAD_REQUEST,
                f"провайдер «{provider}» не поддерживается. Доступны: "
                f"{', '.join(SUPPORTED_PROVIDERS)}",
                "unknown_provider",
            )
        config = body.get("config") or {}
        token = config.get("bot_token") or body.get("bot_token")
        # проверяем, что канал действительно собирается
        channel = build_channel(provider, {"bot_token": token,
                                           "api_base": config.get("api_base")})
        warning = None
        if provider == "telegram" and token:
            try:
                me = channel.get_me()  # type: ignore[attr-defined]
                warning = f"бот подтверждён: @{me.get('username')}"
            except Exception as exc:  # noqa: BLE001
                warning = f"токен не подтверждён: {exc}"

        row = kb_repo.create_channel(
            self.org, provider,
            display_name=body.get("display_name") or provider,
            bot_token=token,
            api_base=config.get("api_base"),
            is_active=bool(body.get("is_active", True)),
        )
        row.pop("bot_token", None)
        return json_response({"channel": row, "check": warning}, HTTPStatus.CREATED)

    def update_channel(self, req: Request, channel_id: str) -> tuple[int, dict[str, str], bytes]:
        body = req.json()
        row = kb_repo.update_channel(
            self.org, parse_uuid(channel_id, "идентификатор канала"),
            display_name=body.get("display_name"),
            bot_token=body.get("bot_token"),
            api_base=body.get("api_base"),
            is_active=body.get("is_active"),
        )
        if not row:
            raise ApiError(HTTPStatus.NOT_FOUND, "канал не найден", "not_found")
        row.pop("bot_token", None)
        return json_response({"channel": row})

    def delete_channel(self, req: Request, channel_id: str) -> tuple[int, dict[str, str], bytes]:
        ok = kb_repo.delete_channel(self.org, parse_uuid(channel_id, "идентификатор канала"))
        if not ok:
            raise ApiError(HTTPStatus.NOT_FOUND, "канал не найден", "not_found")
        return json_response({"deleted": True})

    # ------------------------------------------------------------------ переписки
    def list_conversations(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        rows = conv_repo.list_conversations(
            self.org,
            limit=req.int_param("limit", 50, 1, 200),
            offset=req.int_param("offset", 0, 0, 100000),
            provider=req.param("provider") or None,
        )
        return json_response({"conversations": rows, "total": conv_repo.count_conversations(self.org)})

    def get_conversation(self, req: Request, conversation_id: str) -> tuple[int, dict[str, str], bytes]:
        conv = conv_repo.get_conversation(self.org, parse_uuid(conversation_id, "идентификатор переписки"))
        if not conv:
            raise ApiError(HTTPStatus.NOT_FOUND, "переписка не найдена", "not_found")
        messages = conv_repo.history(self.org, parse_uuid(conversation_id, "идентификатор переписки"), limit=500)
        lead = lead_repo.latest_lead_for_conversation(self.org, parse_uuid(conversation_id, "идентификатор переписки"))
        return json_response({
            "conversation": conv,
            "messages": [
                {
                    "id": str(m.id),
                    "direction": m.direction,
                    "body": humanize(m.body),
                    "status": m.delivery_status,
                    "created_at": m.sent_at.isoformat() if isinstance(m.sent_at, datetime) else m.sent_at,
                }
                for m in messages
            ],
            "lead": lead,
        })

    # ------------------------------------------------------------------ заявки
    @staticmethod
    def _with_total(row: dict) -> dict:
        """Добавляет сумму для показа.

        Ноль копеек значит, что суммы ещё нет: показывать «0 ₽» нельзя,
        клиент прочитает это как бесплатное проживание.
        """
        row["total_display"] = (
            format_money(row["total_minor"]) if row.get("total_minor") else None
        )
        return row

    def list_leads(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        rows = lead_repo.list_leads(
            self.org,
            limit=req.int_param("limit", 50, 1, 200),
            offset=req.int_param("offset", 0, 0, 100000),
            status=req.param("status") or None,
        )
        for row in rows:
            self._with_total(row)
        return json_response({"leads": rows, "counters": lead_repo.lead_counters(self.org)})

    def get_lead(self, req: Request, lead_id: str) -> tuple[int, dict[str, str], bytes]:
        lead = lead_repo.get_lead(self.org, parse_uuid(lead_id, "идентификатор заявки"))
        if not lead:
            raise ApiError(HTTPStatus.NOT_FOUND, "заявка не найдена", "not_found")
        self._with_total(lead)
        if lead.get("conversation_id"):
            lead["messages"] = [
                {"direction": m.direction, "body": humanize(m.body),
                 "created_at": m.sent_at.isoformat() if isinstance(m.sent_at, datetime) else m.sent_at}
                for m in conv_repo.history(self.org, lead["conversation_id"], limit=200)
            ]
        return json_response({"lead": lead})

    # ------------------------------------------------------------------ база знаний
    def list_knowledge(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        rows = kb_repo.list_knowledge(self.org, only_active=req.param("all") != "1")
        return json_response({"entries": rows})

    def create_knowledge(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        body = req.json()
        question = (body.get("question") or "").strip()
        answer = (body.get("answer") or "").strip()
        if not question or not answer:
            raise ApiError(HTTPStatus.BAD_REQUEST,
                           "нужны поля question и answer", "missing_field")
        row = kb_repo.create_knowledge(
            self.org, question, answer,
            topic=body.get("topic"), is_active=bool(body.get("is_active", True)),
        )
        return json_response({"entry": row}, HTTPStatus.CREATED)

    def update_knowledge(self, req: Request, entry_id: str) -> tuple[int, dict[str, str], bytes]:
        body = req.json()
        row = kb_repo.update_knowledge(
            self.org, parse_uuid(entry_id, "идентификатор записи"),
            question=body.get("question"), answer=body.get("answer"),
            topic=body.get("topic"), is_active=body.get("is_active"),
        )
        if not row:
            raise ApiError(HTTPStatus.NOT_FOUND, "запись не найдена", "not_found")
        return json_response({"entry": row})

    def delete_knowledge(self, req: Request, entry_id: str) -> tuple[int, dict[str, str], bytes]:
        ok = kb_repo.delete_knowledge(self.org, parse_uuid(entry_id, "идентификатор записи"))
        if not ok:
            raise ApiError(HTTPStatus.NOT_FOUND, "запись не найдена", "not_found")
        return json_response({"deleted": True})

    # ------------------------------------------------------------------ объекты
    def list_properties(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        return json_response({"properties": unit_repo.list_properties(self.org)})

    def list_units(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        units = unit_repo.list_units(self.org)
        for u in units:
            u["base_price_display"] = format_money(u.get("base_price_minor") or 0)
        return json_response({"units": units})

    # ------------------------------------------------------------------ демо-чат
    def webchat_send(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        """Сообщение из демо-чата. Проходит тот же путь, что и вебхук канала."""
        body = req.json()
        text = (body.get("text") or "").strip()
        if not text:
            raise ApiError(HTTPStatus.BAD_REQUEST, "пустое сообщение", "missing_field")
        chat_id = str(body.get("conversation_id") or "demo")
        result = self._handle_message(
            provider="webchat", external_conversation_id=chat_id,
            text=text, external_message_id=body.get("message_id"),
        )
        return json_response({
            "reply": result["reply"],
            "conversation_id": result["conversation_id"],
            "tool_calls": result["tool_calls"],
            "used_fallback": result["used_fallback"],
            "error": result["error"],
        })

    def webchat_poll(self, req: Request) -> tuple[int, dict[str, str], bytes]:
        chat_id = req.param("conversation_id") or "demo"
        conv = conv_repo.find_conversation(self.org, "webchat", chat_id)
        if not conv:
            return json_response({"messages": []})
        messages = conv_repo.history(self.org, conv["id"], limit=200)
        return json_response({
            "conversation_id": str(conv["id"]),
            "messages": [
                {"direction": m.direction, "body": humanize(m.body),
                 "created_at": m.sent_at.isoformat() if isinstance(m.sent_at, datetime) else m.sent_at}
                for m in messages
            ],
        })

    # ------------------------------------------------------------------ вебхук
    def webhook(self, req: Request, provider: str) -> tuple[int, dict[str, str], bytes]:
        """Приём сообщений от любого канала.

        Payload разбирает сам канал, поэтому добавление нового провайдера
        не требует правок здесь.
        """
        payload = req.json()

        # канал может быть не настроен: это не сбой сервера, а понятный отказ
        try:
            channel = self._channel_for(provider)
        except Exception as exc:  # noqa: BLE001
            log.warning("канал %s недоступен: %s", provider, exc)
            raise ApiError(
                HTTPStatus.SERVICE_UNAVAILABLE,
                f"канал «{provider}» не принимает сообщения: {exc}",
                "channel_unavailable",
            ) from exc

        if provider == "telegram" and "callback_query" in payload:
            return json_response({"ok": True, "skipped": "callback_query"})

        incoming = channel.parse_incoming(payload)
        if not incoming:
            # не наше сообщение (стикер, картинка, служебное): подтверждаем и молчим
            return json_response({"ok": True, "skipped": True})

        result = self._handle_message(
            provider=incoming.provider,
            external_conversation_id=incoming.external_conversation_id,
            text=incoming.text,
            external_message_id=incoming.external_message_id,
            sender_name=incoming.sender_name,
        )

        # отправляем ответ обратно в канал
        delivered = True
        if result["error"] == "duplicate_inbound":
            # телеграм может прислать один и тот же update дважды:
            # повторно отвечать нельзя, иначе клиент получит дубль
            return json_response({
                "ok": True,
                "skipped": True,
                "reason": "duplicate_inbound",
                "conversation_id": result["conversation_id"],
            })

        if result["reply"]:
            conv = conv_repo.find_conversation(
                self.org, incoming.provider, incoming.external_conversation_id
            )
            delivered = channel.send_reply(incoming.external_conversation_id, result["reply"])
            if conv:
                last = conv_repo.history(self.org, conv["id"], limit=1)
                if last:
                    conv_repo.set_message_status(
                        self.org, last[0].id,
                        "delivered" if delivered else "failed",
                    )

        return json_response({
            "ok": True,
            "reply": result["reply"],
            "conversation_id": result["conversation_id"],
            "delivered": delivered,
            "tool_calls": result["tool_calls"],
            "used_fallback": result["used_fallback"],
            "error": result["error"],
        })

    # ------------------------------------------------------------------ общее
    def _channel_for(self, provider: str):
        config = kb_repo.get_channel_config(self.org, provider) or {}
        return build_channel(provider, config)

    def _handle_message(self, *, provider: str, external_conversation_id: str, text: str,
                        external_message_id: str | None = None,
                        sender_name: str | None = None) -> dict[str, Any]:
        account_id = kb_repo.channel_account_id(self.org, provider)
        result = handle_incoming(
            org=self.org, llm=self.llm, provider=provider,
            external_conversation_id=external_conversation_id,
            text=text, channel_account_id=account_id,
            today=self._today(), external_message_id=external_message_id,
        )
        return {
            "reply": result.reply,
            "conversation_id": str(result.conversation_id),
            "tool_calls": result.tool_calls,
            "used_fallback": result.used_fallback,
            "error": result.error,
        }
