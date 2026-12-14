"""Wake word только в начале фразы."""

from audio import has_wake_word, starts_with_wake_word


def test_start_matches() -> None:
    assert starts_with_wake_word("пятница время")
    assert starts_with_wake_word("пятницу, скажи время")
    assert starts_with_wake_word("Пятница, время")


def test_middle_does_not_match() -> None:
    # Посторонняя речь с «пятница» в середине не должна будить.
    assert not starts_with_wake_word("привет пятница как дела")
    assert not starts_with_wake_word("я сказал пятница время")
    assert not starts_with_wake_word("сегодня пятница погода")


def test_has_wake_still_finds_middle() -> None:
    # Старая функция осталась для тестов/stop, но в цикле не используется.
    assert has_wake_word("привет пятница")
