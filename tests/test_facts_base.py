"""Локальная база фактов: topics и уровни."""

from facts_base import build_fact_prompt, find_topic, get_fact, topic_key


def test_find_topic_forms() -> None:
    assert find_topic("расскажи про котов") == "кот"
    assert find_topic("что такое гравитация") == "гравитация"
    assert find_topic("как работает процессор") == "процессор"
    assert find_topic("абракадабра") is None


def test_topic_key() -> None:
    assert topic_key("кошек") == "кот"
    assert topic_key("оперативная") == "память"
    assert topic_key("марса") == "марс"


def test_fact_levels_are_different() -> None:
    first = get_fact("кот", 0)
    second = get_fact("кот", 1)
    third = get_fact("кот", 2)
    assert first and second and third
    assert len({first, second, third}) == 3


def test_fact_missing() -> None:
    assert get_fact("неизвестно") is None


def test_ground_truth_prompt() -> None:
    prompt = build_fact_prompt("марс")
    assert "проверенные факты" in prompt.lower()
    assert "Олимп" in prompt
