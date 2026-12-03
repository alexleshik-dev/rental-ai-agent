"""Модели предметной области."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID


@dataclass
class Guest:
    id: UUID | None = None
    display_name: str = ""
    phone_normalized: str | None = None
    email_normalized: str | None = None


@dataclass
class Conversation:
    id: UUID
    organization_id: UUID
    channel_account_id: UUID | None
    provider: str
    external_conversation_id: str
    guest_id: UUID | None = None
    status: str = "open"
    guest: Guest | None = None
    lead_id: UUID | None = None
    lead_status: str | None = None


@dataclass
class Message:
    id: UUID
    direction: str
    body: str
    sent_at: Any
    delivery_status: str = "received"


@dataclass
class UnitOffer:
    """Найденный вариант размещения."""

    unit_id: UUID
    unit_name: str
    property_id: UUID
    property_name: str
    city: str | None
    address: str
    metro: str | None
    description: str
    capacity: int | None
    amenities: list[str] = field(default_factory=list)
    house_rules: str | None = None
    surcharge_conditions: str | None = None
    minimum_stay_nights: int | None = None
    deposit_minor: int | None = None
    check_in_time_start: str | None = None
    check_out_time_end: str | None = None
    total_minor: int = 0
    nights: int = 0
    price_breakdown: list[dict[str, Any]] = field(default_factory=list)

    @property
    def price_per_night_minor(self) -> int:
        return int(self.total_minor / self.nights) if self.nights else 0


@dataclass
class StayingRequest:
    """Параметры запроса клиента, накопленные в диалоге."""

    check_in: date | None = None
    check_out: date | None = None
    guests: int | None = None
    city: str | None = None
    max_price_minor: int | None = None

    def missing(self) -> list[str]:
        need = []
        if self.check_in is None:
            need.append("check_in")
        if self.check_out is None:
            need.append("check_out")
        if self.guests is None:
            need.append("guests")
        return need

    def is_complete(self) -> bool:
        return not self.missing()

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_in": self.check_in.isoformat() if self.check_in else None,
            "check_out": self.check_out.isoformat() if self.check_out else None,
            "guests": self.guests,
            "city": self.city,
            "max_price_minor": self.max_price_minor,
        }

    @staticmethod
    def from_dict(data: dict[str, Any] | None) -> "StayingRequest":
        d = data or {}
        ci = d.get("check_in")
        co = d.get("check_out")
        return StayingRequest(
            check_in=date.fromisoformat(ci) if isinstance(ci, str) and ci else None,
            check_out=date.fromisoformat(co) if isinstance(co, str) and co else None,
            guests=d.get("guests"),
            city=d.get("city"),
            max_price_minor=d.get("max_price_minor"),
        )


@dataclass
class SearchResult:
    offers: list[UnitOffer] = field(default_factory=list)
    reason: str | None = None
    total_available_before_filter: int = 0
