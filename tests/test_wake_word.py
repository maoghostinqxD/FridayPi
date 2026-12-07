"""Wake word «пятница» во всех формах и стоп-слово."""

import pytest

from audio import has_wake_word, is_stop_command, normalize, strip_wake_word


@pytest.mark.parametrize(
    "text",
    [
        "пятница",
        "Пятница, время",
        "эй пятницу",
        "пятницы",
        "пятницей",
        "пятнице",
        "ПЯТНИЦА погода",
    ],
)
def test_wake_word_forms(text: str) -> None:
    assert has_wake_word(text)


@pytest.mark.parametrize("text", ["", "сколько времени", "понедельник", "привет"])
def test_no_wake_word(text: str) -> None:
    assert not has_wake_word(text)


def test_strip_wake_word() -> None:
    assert strip_wake_word("Пятница, время") == "время"
    assert strip_wake_word("эй пятница время") == "эй время"
    assert strip_wake_word("пятница") == ""


def test_normalize() -> None:
    assert normalize("Пятница, Ёлка!") == "пятница елка"


@pytest.mark.parametrize(
    "text",
    [
        "стоп",
        "Стоп!",
        "стоп стоп",
        "пятница стоп",
        "Пятница, стоп!",
        "стоп пятница",
        "остановись",
        "хватит",
    ],
)
def test_stop_command(text: str) -> None:
    assert is_stop_command(text)


@pytest.mark.parametrize(
    "text", ["привет", "", "стол", "что такое остановка автобуса"]
)
def test_not_stop_command(text: str) -> None:
    assert not is_stop_command(text)
