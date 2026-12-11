"""Живые реплики и контекст разговора."""

from conversation import Conversation, has_enough_topic


def test_greeting() -> None:
    chat = Conversation(seed=1)
    answer = chat.respond("привет")
    assert "Пятниц" in answer or "Здравств" in answer or "Давайте" in answer


def test_thanks_and_goodbye() -> None:
    chat = Conversation(seed=2)
    assert chat.respond("спасибо")
    assert chat.respond("пока")


def test_topic_is_remembered() -> None:
    chat = Conversation(seed=3)
    chat.respond("расскажи про оперативную память")
    assert chat.topic and "память" in chat.topic


def test_follow_up_uses_topic() -> None:
    chat = Conversation(seed=4)
    chat.respond("расскажи про оперативную память")
    result = chat.follow_up("а про его вид")
    assert result and "DDR" in result
    assert chat.follow_up("расскажи про Марс") is None


def test_follow_up_about_cat_breeds() -> None:
    chat = Conversation(seed=8)
    chat.respond("расскажи про котов")
    result = chat.follow_up("а про какой-нибудь конкретный вид")
    assert result and "сиамская" in result


def test_topic_reset() -> None:
    chat = Conversation(seed=5)
    chat.respond("расскажи про чай")
    chat.respond("хватит")
    assert chat.topic is None


def test_new_question_does_not_reuse_old_topic() -> None:
    chat = Conversation(seed=9)
    chat.respond("расскажи про чай")
    assert chat.fact_for("привет") is None
    assert chat.fact_for("время") is None
    assert chat.fact_for("сколько времени") is None
    assert chat.fact_for("пятница, время") is None


def test_last_action_undo() -> None:
    chat = Conversation(seed=6)
    chat.note_action("таймер")
    assert chat.undo_action() == "таймер"
    assert chat.undo_action() is None


def test_has_enough_topic() -> None:
    assert not has_enough_topic("его вид")
    assert has_enough_topic("расскажи про оперативную память")
