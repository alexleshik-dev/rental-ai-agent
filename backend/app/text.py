"""Приведение текста к виду, пригодному для чтения человеком.

Модель пишет ответы разметкой markdown и любит длинное тире, а клиент
читает их в мессенджере или в кабинете, где звёздочки и решётки видны как
обычные символы. Здесь собрана чистка в одном месте, чтобы одинаково
применять её и к новым ответам, и к тому, что уже лежит в базе.
"""

from __future__ import annotations

import re


def _range(match: re.Match[str]) -> str:
    """Диапазон дат и чисел: «20 — 23» читается лучше как «20-23»."""
    return f"{match.group(1)}-{match.group(2)}"


# «10 500 руб», «4000 рублей», «5 000 р.» -> «10 500 ₽».
# Модель пересказывает суммы своими словами, поэтому валюта в ответах
# разъезжается с тем, что вернули инструменты. Приводим к одному виду.
_MONEY_WORDS = re.compile(
    r"(\d[\d\s\u00a0.,]*)\s*(?:руб(?:\.|лей|ля|ль)?|р\.)(?![а-яё])",
    re.IGNORECASE,
)


def _amount(raw: str) -> str:
    """Число суммы: «10,500» это разделитель разрядов, а не дробь."""
    digits = raw.strip().replace("\u00a0", " ")
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", digits):
        return digits.replace(",", "\u00a0")
    return digits


def _ruble(match: re.Match[str]) -> str:
    return f"{_amount(match.group(1))}\u00a0₽"


def humanize(text: str) -> str:
    """Убирает машинные признаки: длинные тире, разметку и разнобой в валюте."""
    if not text:
        return text

    cleaned = re.sub(r"(\d)\s*[—–]\s*(\d)", _range, text)

    cleaned = cleaned.replace(" — ", ", ").replace(" – ", ", ")
    cleaned = cleaned.replace("—", " - ").replace("–", " - ")

    # разметка markdown: **жирный**, __подчёркнутый__, ## заголовок, `код`
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"(?<!\w)__(.+?)__(?!\w)", r"\1", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"\*(.+?)\*", r"\1", cleaned)
    cleaned = re.sub(r"^#{1,6}\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)

    cleaned = _MONEY_WORDS.sub(_ruble, cleaned)

    while "  " in cleaned:
        cleaned = cleaned.replace("  ", " ")
    cleaned = cleaned.replace(" ,", ",")
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    return cleaned.strip()
