"""Русские числительные, длительности и склонения для голосовых команд."""

from __future__ import annotations

import re

_TOKEN_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)

_UNITS = {
    "ноль": 0,
    "один": 1,
    "одна": 1,
    "одно": 1,
    "два": 2,
    "две": 2,
    "три": 3,
    "четыре": 4,
    "пять": 5,
    "шесть": 6,
    "семь": 7,
    "восемь": 8,
    "девять": 9,
}
_TEENS = {
    "десять": 10,
    "одиннадцать": 11,
    "двенадцать": 12,
    "тринадцать": 13,
    "четырнадцать": 14,
    "пятнадцать": 15,
    "шестнадцать": 16,
    "семнадцать": 17,
    "восемнадцать": 18,
    "девятнадцать": 19,
}
_TENS = {
    "двадцать": 20,
    "тридцать": 30,
    "сорок": 40,
    "пятьдесят": 50,
    "шестьдесят": 60,
    "семьдесят": 70,
    "восемьдесят": 80,
    "девяносто": 90,
}
_HUNDREDS = {
    "сто": 100,
    "двести": 200,
    "триста": 300,
    "четыреста": 400,
    "пятьсот": 500,
    "шестьсот": 600,
    "семьсот": 700,
    "восемьсот": 800,
    "девятьсот": 900,
}
_NUMBER_WORDS = {**_UNITS, **_TEENS, **_TENS, **_HUNDREDS}


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower().replace("ё", "е"))


def plural(number: int, one: str, few: str, many: str) -> str:
    """Русское склонение: 1 час, 2 часа, 5 часов, 11 часов, 21 час."""
    number = abs(number) % 100
    if 11 <= number <= 14:
        return many
    number %= 10
    if number == 1:
        return one
    if 2 <= number <= 4:
        return few
    return many


def number_value(word: str) -> int | None:
    word = word.lower().replace("ё", "е")
    if word.isdigit():
        return int(word)
    return _NUMBER_WORDS.get(word)


def parse_number(words) -> int | None:
    """Сумма числительных подряд: «двадцать пять» → 25."""
    total = 0
    found = False
    for word in words:
        value = number_value(word)
        if value is None:
            if found:
                break
            continue
        total += value
        found = True
    return total if found else None


def parse_number_sequence(words) -> list[int]:
    """Несколько чисел подряд: «семь тридцать» → [7, 30]."""
    results: list[int] = []
    current = 0
    for word in words:
        value = number_value(word)
        if value is None:
            continue
        if value >= 10 and current and current % 10 != 0:
            results.append(current)
            current = 0
        current += value
    if current:
        results.append(current)
    return results


def parse_duration(text: str) -> int | None:
    """«10 минут», «один час тридцать минут», «полчаса» → секунды."""
    total = 0
    current = 0
    found = False
    for word in tokenize(text):
        if word in {"полчаса", "получаса"}:
            total += 30 * 60
            found = True
            continue
        factor = _duration_factor(word)
        if factor:
            total += (current or 1) * factor
            current = 0
            found = True
            continue
        value = number_value(word)
        if value is not None:
            current += value
    return total if found and total > 0 else None


def _duration_factor(word: str) -> int:
    if word.startswith("секунд"):
        return 1
    if word.startswith("минут"):
        return 60
    if word.startswith("час"):
        return 3600
    return 0
