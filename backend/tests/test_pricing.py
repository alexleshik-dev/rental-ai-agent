"""Проверка логики подбора, доступности и расчёта цены.

Здесь нет языковой модели: считается только то, что должно быть верно всегда.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.config import format_money, money
from app.models import StayingRequest
from app.repo import units as unit_repo


@pytest.fixture(scope="module")
def org() -> UUID:
    return UUID("11111111-1111-1111-1111-111111111111")


# ---------------------------------------------------------------------------
# Деньги
# ---------------------------------------------------------------------------
def test_деньги_переводятся_из_копеек():
    assert money(350000) == Decimal("3500")
    # пробелы неразрывные: иначе сумма рвётся в узкой колонке кабинета
    assert format_money(1050000) == "10\u00a0500\u00a0₽"
    assert format_money(0) == "0\u00a0₽"
    assert format_money(None) == "0\u00a0₽"


def test_ночи_между_датами_исключают_день_выезда():
    nights = unit_repo.nights_between(date(2026, 11, 20), date(2026, 11, 23))
    assert nights == [date(2026, 11, 20), date(2026, 11, 21), date(2026, 11, 22)]
    assert len(nights) == 3


def test_нулевой_срок_не_даёт_ночей():
    assert unit_repo.nights_between(date(2026, 11, 20), date(2026, 11, 20)) == []


# ---------------------------------------------------------------------------
# Подбор
# ---------------------------------------------------------------------------
def test_сценарий_из_задания_находит_варианты(org):
    """Двое, 20-23 ноября, до 5000 за ночь."""
    result = unit_repo.search_units(
        org,
        StayingRequest(
            check_in=date(2026, 11, 20),
            check_out=date(2026, 11, 23),
            guests=2,
            max_price_minor=500000,
        ),
    )
    assert result.offers, "должны найтись варианты"
    for offer in result.offers:
        assert offer.nights == 3
        assert offer.capacity >= 2
        # средняя цена за ночь не выше бюджета
        assert offer.price_per_night_minor <= 500000
        # сумма равна сумме ночей из разбивки
        assert offer.total_minor == sum(item["price_minor"] for item in offer.price_breakdown)


def test_цена_на_выходные_выше_базовой(org):
    """Пятница и суббота тарифицируются как выходные.

    Сравниваем среднюю цену за ночь на промежутках одинаковой длины:
    17-20 ноября (вт, ср, чт) и 20-23 ноября (пт, сб, вс).
    Проверяем только варианты без отдельного тарифа на эти даты: тариф
    по условию задачи главнее выходного, поэтому там цены совпадут.
    """
    weekday = unit_repo.search_units(
        org,
        StayingRequest(check_in=date(2026, 11, 17), check_out=date(2026, 11, 20), guests=2),
    )
    weekend = unit_repo.search_units(
        org,
        StayingRequest(check_in=date(2026, 11, 20), check_out=date(2026, 11, 23), guests=2),
    )

    def average_by_unit(result) -> dict[str, tuple[int, bool]]:
        out: dict[str, tuple[int, bool]] = {}
        for offer in result.offers:
            has_rate = any(item["source"] == "тариф" for item in offer.price_breakdown)
            out[offer.unit_name] = (offer.total_minor // offer.nights, has_rate)
        return out

    weekday_map = average_by_unit(weekday)
    weekend_map = average_by_unit(weekend)
    common = set(weekday_map) & set(weekend_map)
    without_rate = [
        name for name in common
        if not weekday_map[name][1] and not weekend_map[name][1]
    ]
    assert without_rate, "нужны варианты без отдельного тарифа на эти даты"

    for unit_name in without_rate:
        assert weekend_map[unit_name][0] > weekday_map[unit_name][0], (
            f"{unit_name}: на выходных средняя цена должна быть выше"
        )


def test_в_разбивке_видны_выходные_ночи(org):
    """Пятница и суббота помечены как выходной тариф."""
    result = unit_repo.search_units(
        org,
        StayingRequest(check_in=date(2026, 11, 20), check_out=date(2026, 11, 23), guests=2),
    )
    assert result.offers
    breakdown = result.offers[0].price_breakdown
    sources = {item["date"]: item["source"] for item in breakdown}
    assert len(breakdown) == 3
    assert sources["2026-11-20"] in {"выходной", "тариф"}
    assert sources["2026-11-21"] in {"выходной", "тариф"}
    assert sources["2026-11-22"] in {"базовый", "тариф"}


def test_слишком_много_гостей_даёт_понятную_причину(org):
    result = unit_repo.search_units(
        org,
        StayingRequest(check_in=date(2026, 11, 20), check_out=date(2026, 11, 23), guests=99),
    )
    assert not result.offers
    assert result.reason, "причина отказа должна быть сформулирована для клиента"


def test_занятые_даты_не_попадают_в_подбор(org):
    """На даты с бронью вариант не предлагается."""
    booked = unit_repo.search_units(
        org,
        StayingRequest(check_in=date(2026, 11, 25), check_out=date(2026, 11, 28), guests=2),
    )
    free_dates = unit_repo.search_units(
        org,
        StayingRequest(check_in=date(2026, 11, 20), check_out=date(2026, 11, 23), guests=2),
    )
    booked_ids = {o.unit_id for o in booked.offers}
    free_ids = {o.unit_id for o in free_dates.offers}
    # вариант, занятый 25-28, не может быть свободен в те же даты
    assert booked_ids, "на занятые даты должны быть другие варианты"
    unavailable = free_ids - booked_ids
    assert unavailable or not booked_ids


def test_бюджет_ниже_всех_цен_даёт_причину(org):
    result = unit_repo.search_units(
        org,
        StayingRequest(
            check_in=date(2026, 11, 20),
            check_out=date(2026, 11, 23),
            guests=2,
            max_price_minor=10000,  # 100 рублей за ночь
        ),
    )
    assert not result.offers
    assert result.reason


def test_фильтр_по_городу_работает(org):
    result = unit_repo.search_units(
        org,
        StayingRequest(
            check_in=date(2026, 11, 20),
            check_out=date(2026, 11, 23),
            guests=2,
            city="Казань",
        ),
    )
    for offer in result.offers:
        assert offer.city == "Казань"


def test_детали_варианта_содержат_правила(org):
    result = unit_repo.search_units(
        org,
        StayingRequest(check_in=date(2026, 11, 20), check_out=date(2026, 11, 23), guests=2),
    )
    assert result.offers
    details = unit_repo.get_unit_details(org, result.offers[0].unit_id)
    assert details is not None
    assert details["unit_name"]
    assert details["property_name"]
    assert "deposit_minor" in details


def test_адрес_прослушивания_настраивается(monkeypatch):
    """В докере нужен 0.0.0.0, иначе проброс порта не работает, а за
    обратным прокси наоборот: приложение не должно торчать в интернет.
    """
    from app.config import Settings

    monkeypatch.delenv("APP_HOST", raising=False)
    assert Settings.from_env().app_host == "0.0.0.0"

    monkeypatch.setenv("APP_HOST", "127.0.0.1")
    assert Settings.from_env().app_host == "127.0.0.1"
