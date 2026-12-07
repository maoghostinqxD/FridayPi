"""Русские числительные и длительности."""

import pytest

from numerals import parse_duration, parse_number, parse_number_sequence


def test_parse_number_words() -> None:
    assert parse_number(["двадцать", "пять"]) == 25
    assert parse_number(["сто", "двадцать"]) == 120


def test_parse_number_digits() -> None:
    assert parse_number(["10"]) == 10


def test_parse_number_none() -> None:
    assert parse_number(["привет"]) is None


def test_sequence_for_alarm() -> None:
    assert parse_number_sequence(["семь", "тридцать"]) == [7, 30]
    assert parse_number_sequence(["девятнадцать", "сорок", "пять"]) == [19, 45]
    assert parse_number_sequence(["двадцать", "пять"]) == [25]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("таймер на 10 минут", 600),
        ("на десять минут", 600),
        ("один час тридцать минут", 5400),
        ("полчаса", 1800),
        ("45 секунд", 45),
        ("две минуты", 120),
    ],
)
def test_parse_duration(text: str, expected: int) -> None:
    assert parse_duration(text) == expected


def test_parse_duration_none() -> None:
    assert parse_duration("просто текст") is None
