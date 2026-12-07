"""Память диалога: сохранение, обрезка, очистка."""

from memory import FactStore, Memory


def test_add_and_reload(tmp_path) -> None:
    path = tmp_path / "memory.json"
    memory = Memory(path, limit=10)
    memory.add("user", "привет")
    memory.add("assistant", "здравствуйте")

    restored = Memory(path, limit=10)
    assert restored.messages == [
        {"role": "user", "content": "привет"},
        {"role": "assistant", "content": "здравствуйте"},
    ]


def test_trim_keeps_limit_and_starts_with_user(tmp_path) -> None:
    memory = Memory(tmp_path / "memory.json", limit=4)
    for index in range(1, 4):
        memory.add("user", f"вопрос {index}")
        memory.add("assistant", f"ответ {index}")
    memory.add("user", "вопрос 4")

    assert len(memory.messages) == 3
    assert memory.messages[0] == {"role": "user", "content": "вопрос 3"}
    assert memory.messages[-1] == {"role": "user", "content": "вопрос 4"}


def test_clear(tmp_path) -> None:
    path = tmp_path / "memory.json"
    memory = Memory(path)
    memory.add("user", "привет")
    memory.clear()
    assert memory.messages == []
    assert Memory(path).messages == []


def test_corrupted_file(tmp_path) -> None:
    path = tmp_path / "memory.json"
    path.write_text("не json", encoding="utf-8")
    assert Memory(path).messages == []


def test_drop_last(tmp_path) -> None:
    memory = Memory(tmp_path / "memory.json")
    memory.add("user", "привет")
    memory.drop_last()
    assert memory.messages == []


def test_context_limit(tmp_path) -> None:
    memory = Memory(tmp_path / "memory.json", limit=10)
    for index in range(3):
        memory.add("user", f"u{index}")
        memory.add("assistant", f"a{index}")
    context = memory.context(limit=4)
    assert len(context) == 4
    assert context[0] == {"role": "user", "content": "u1"}
    assert context[-1] == {"role": "assistant", "content": "a2"}


def test_fact_store_persists_and_deduplicates(tmp_path) -> None:
    path = tmp_path / "facts.json"
    facts = FactStore(path)
    facts.add("меня зовут Артём")
    facts.add("меня зовут Артём")
    facts.add("люблю чай")
    assert FactStore(path).all() == ["меня зовут Артём", "люблю чай"]

    facts.clear()
    assert FactStore(path).all() == []
