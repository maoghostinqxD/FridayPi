"""Википедия: сокращение текста и разбор ответов API."""

from knowledge import shorten, wikipedia_answer


def test_shorten_limits_sentences() -> None:
    text = "Первое. Второе. Третье. Четвёртое."
    assert shorten(text, max_sentences=2) == "Первое. Второе."


def test_shorten_limits_chars() -> None:
    text = "Очень длинное первое предложение с большим количеством слов. Второе."
    result = shorten(text, max_sentences=3, max_chars=30)
    assert len(result) <= 31
    assert result.endswith("…")


def test_shorten_removes_stress_marks() -> None:
    assert shorten("Операти́вная па́мять.") == "Оперативная память."


def test_wikipedia_answer(monkeypatch) -> None:
    def fake_get_json(url, timeout):
        if "action=query" in url:
            return {"query": {"search": [{"title": "Чай"}]}}
        return {
            "type": "standard",
            "extract": "Чай — напиток. Его пьют. Ещё один факт. И четвёртый.",
        }

    monkeypatch.setattr("knowledge._get_json", fake_get_json)
    answer = wikipedia_answer("чай")
    assert answer is not None
    assert answer.startswith("Чай")
    assert answer.count(".") <= 3


def test_wikipedia_disambiguation(monkeypatch) -> None:
    def fake_get_json(url, timeout):
        if "action=query" in url:
            return {"query": {"search": [{"title": "Марс"}]}}
        return {"type": "disambiguation", "extract": "Марс — многозначный термин."}

    monkeypatch.setattr("knowledge._get_json", fake_get_json)
    assert wikipedia_answer("марс") is None


def test_wikipedia_network_error(monkeypatch) -> None:
    def boom(url, timeout):
        raise OSError("нет сети")

    monkeypatch.setattr("knowledge._get_json", boom)
    assert wikipedia_answer("чай") is None
