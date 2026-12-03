"""Запросы по объектам, номерам, тарифам и занятости."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from ..config import format_money
from ..db import cursor, fetch_all, fetch_one
from ..models import SearchResult, StayingRequest, UnitOffer


def nights_between(check_in: date, check_out: date) -> list[date]:
    """Список ночей. Начало включено, конец исключён."""
    out: list[date] = []
    cur = check_in
    while cur < check_out:
        out.append(cur)
        cur = date.fromordinal(cur.toordinal() + 1)
    return out


def _rate_for_night(cur, org: UUID, unit_id: UUID, night: date) -> dict[str, Any] | None:
    cur.execute(
        """
        SELECT price_minor, min_stay
        FROM rental_unit_rates
        WHERE organization_id = %s AND unit_id = %s
          AND start_date <= %s AND end_date > %s
        ORDER BY start_date DESC
        LIMIT 1
        """,
        (org, unit_id, night, night),
    )
    return cur.fetchone()


def search_units(org: UUID, req: StayingRequest, limit: int = 6) -> SearchResult:
    """Подбор свободных вариантов под параметры запроса.

    Отбирает активные номера активных объектов, которые:
      - вмещают нужное число гостей;
      - не пересекаются с активными бронями;
      - не попадают в закрытые периоды;
      - соблюдают минимальную длительность проживания (карточка и тариф);
      - укладываются в бюджет клиента, если он задан.
    """
    if not req.check_in or not req.check_out:
        return SearchResult(reason="не указаны даты заезда и выезда")

    nights = nights_between(req.check_in, req.check_out)
    if not nights:
        return SearchResult(reason="дата выезда должна быть позже даты заезда")

    guests = req.guests or 1

    with cursor() as cur:
        cur.execute(
            """
            SELECT
                u.id                AS unit_id,
                u.name              AS unit_name,
                u.capacity          AS capacity,
                u.base_price_minor  AS base_price_minor,
                COALESCE(u.weekend_price_minor, u.base_price_minor) AS weekend_price_minor,
                p.id                AS property_id,
                p.name              AS property_name,
                p.city              AS city,
                p.address           AS address,
                p.metro             AS metro,
                p.description       AS description,
                p.amenities         AS amenities,
                p.house_rules       AS house_rules,
                p.surcharge_conditions AS surcharge_conditions,
                p.minimum_stay_nights  AS minimum_stay_nights,
                p.deposit_minor     AS deposit_minor,
                p.check_in_time_start  AS check_in_time_start,
                p.check_out_time_end   AS check_out_time_end
            FROM rental_units u
            JOIN rental_properties p
              ON p.organization_id = u.organization_id AND p.id = u.property_id
            WHERE u.organization_id = %(org)s
              AND u.status = 'active'
              AND p.status = 'active'
              AND COALESCE(u.capacity, 0) >= %(guests)s
              AND NOT EXISTS (
                  SELECT 1 FROM bookings b
                  WHERE b.organization_id = u.organization_id
                    AND b.unit_id = u.id
                    AND b.status NOT IN ('cancelled', 'no_show')
                    AND b.check_in < %(co)s AND b.check_out > %(ci)s
              )
              AND NOT EXISTS (
                  SELECT 1 FROM availability_blocks ab
                  WHERE ab.organization_id = u.organization_id
                    AND ab.unit_id = u.id
                    AND ab.released_at IS NULL
                    AND ab.start_date < %(co)s AND ab.end_date > %(ci)s
              )
              AND (%(city)s::text IS NULL OR lower(COALESCE(p.city, '')) = lower(%(city)s::text))
            ORDER BY u.base_price_minor
            """,
            {
                "org": org,
                "guests": guests,
                "ci": req.check_in,
                "co": req.check_out,
                "city": req.city,
            },
        )
        rows = list(cur.fetchall())

        if not rows:
            return SearchResult(
                reason="на эти даты для такого числа гостей свободных вариантов нет"
            )

        offers: list[UnitOffer] = []
        for row in rows:
            total = 0
            breakdown: list[dict[str, Any]] = []
            min_stay_required = 0

            for night in nights:
                rate = _rate_for_night(cur, org, row["unit_id"], night)
                if rate:
                    price = int(rate["price_minor"])
                    source = "тариф"
                    min_stay_required = max(min_stay_required, int(rate["min_stay"] or 1))
                elif night.isoweekday() in (5, 6) and (row["weekend_price_minor"] or 0) > 0:
                    price = int(row["weekend_price_minor"])
                    source = "выходной"
                else:
                    price = int(row["base_price_minor"])
                    source = "базовый"

                total += price
                breakdown.append({
                    "date": night.isoformat(),
                    "price_minor": price,
                    "source": source,
                })

            card_min = int(row["minimum_stay_nights"] or 0)
            need_min = max(min_stay_required, card_min)
            if len(nights) < need_min:
                continue

            offer = UnitOffer(
                unit_id=row["unit_id"],
                unit_name=row["unit_name"],
                property_id=row["property_id"],
                property_name=row["property_name"],
                city=row["city"],
                address=row["address"],
                metro=row["metro"],
                description=row["description"],
                capacity=row["capacity"],
                amenities=list(row["amenities"] or []),
                house_rules=row["house_rules"],
                surcharge_conditions=row["surcharge_conditions"],
                minimum_stay_nights=need_min or None,
                deposit_minor=row["deposit_minor"],
                check_in_time_start=row["check_in_time_start"],
                check_out_time_end=row["check_out_time_end"],
                total_minor=total,
                nights=len(nights),
                price_breakdown=breakdown,
            )

            if req.max_price_minor and offer.price_per_night_minor > req.max_price_minor:
                continue
            offers.append(offer)

    offers.sort(key=lambda o: o.total_minor)
    if not offers:
        hint = ""
        if req.max_price_minor:
            hint = f" в пределах {format_money(req.max_price_minor)} за ночь"
        return SearchResult(
            offers=[],
            reason=f"свободные варианты есть, но ни один не подходит по условиям{hint}",
            total_available_before_filter=len(rows),
        )

    return SearchResult(offers=offers[:limit], total_available_before_filter=len(rows))


def get_unit_details(org: UUID, unit_id: UUID) -> dict[str, Any] | None:
    return fetch_one(
        """
        SELECT
            u.id AS unit_id, u.name AS unit_name, u.capacity,
            u.base_price_minor, u.weekend_price_minor, u.currency, u.status,
            p.id AS property_id, p.name AS property_name, p.city, p.address,
            p.metro, p.description, p.amenities, p.house_rules,
            p.surcharge_conditions, p.minimum_stay_nights, p.deposit_minor,
            p.check_in_time_start, p.check_out_time_end
        FROM rental_units u
        JOIN rental_properties p
          ON p.organization_id = u.organization_id AND p.id = u.property_id
        WHERE u.organization_id = %s AND u.id = %s
        """,
        (org, unit_id),
    )


def list_cities(org: UUID) -> list[str]:
    rows = fetch_all(
        """
        SELECT DISTINCT p.city
        FROM rental_units u
        JOIN rental_properties p
          ON p.organization_id = u.organization_id AND p.id = u.property_id
        WHERE u.organization_id = %s AND u.status = 'active' AND p.status = 'active'
          AND p.city IS NOT NULL AND p.city <> ''
        ORDER BY p.city
        """,
        (org,),
    )
    return [r["city"] for r in rows]


def list_properties(org: UUID) -> list[dict[str, Any]]:
    return fetch_all(
        """
        SELECT
            p.id, p.name, p.city, p.address, p.metro, p.description,
            p.max_guests, p.amenities, p.minimum_stay_nights, p.deposit_minor,
            p.check_in_time_start, p.check_out_time_end, p.status,
            (SELECT count(*) FROM rental_units u
              WHERE u.organization_id=p.organization_id AND u.property_id=p.id
                AND u.status='active') AS units_count
        FROM rental_properties p
        WHERE p.organization_id=%s
        ORDER BY p.city, p.name
        """,
        (org,),
    )


def list_units(org: UUID) -> list[dict[str, Any]]:
    """Номера и квартиры организации вместе с объектом, для кабинета."""
    return fetch_all(
        """
        SELECT
            u.id, u.name, u.capacity, u.base_price_minor, u.weekend_price_minor,
            u.currency, u.status,
            p.id AS property_id, p.name AS property_name, p.city
        FROM rental_units u
        JOIN rental_properties p
          ON p.organization_id = u.organization_id AND p.id = u.property_id
        WHERE u.organization_id=%s
        ORDER BY p.city, p.name, u.name
        """,
        (org,),
    )
