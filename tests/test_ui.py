"""Консольный UI: wake word подставляется автоматически."""

import pytest

pytest.importorskip("rich")

from ui import ensure_wake_word  # noqa: E402


def test_adds_wake_word() -> None:
    assert ensure_wake_word("время") == "пятница, время"


def test_keeps_existing_wake_word() -> None:
    assert ensure_wake_word("Пятница, время") == "Пятница, время"


def test_all_forms_are_kept() -> None:
    assert ensure_wake_word("пятницу время") == "пятницу время"


def test_empty() -> None:
    assert ensure_wake_word("   ") == ""
