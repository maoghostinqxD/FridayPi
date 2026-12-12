"""Живые реплики Friday: она участница диалога, а не кнопочный скрипт."""

from __future__ import annotations

import random
import re
import threading

from audio import normalize
from facts_base import find_topic, get_fact, topic_key

_TOPIC_STOP = {
    "хватит",
    "забудь",
    "отмени",
    "закрой",
    "выход",
    "пока",
    "до свидания",
}
_FOLLOWUP_WORDS = {
    "конкретный",
    "конкретную",
    "какой-нибудь",
    "какая-нибудь",
    "какое-нибудь",
    "какой",
    "какая",
    "какое",
    "нибудь",
    "ещё",
    "еще",
    "другой",
    "другая",
    "другое",
    "этот",
    "эта",
    "эти",
    "тот",
    "та",
    "той",
    "его",
    "ее",
    "их",
}
_SUBJECT_WORDS = {
    "кот", "коты", "котов", "коту", "котами", "котах",
    "кошка", "кошки", "кошек", "кошках",
    "собака", "собаки", "собаку", "птица", "птицы", "рыба", "рыбы",
}


class Conversation:
    """Слушает реплики, помнит тему и выбирает живую форму ответа."""

    def __init__(self, seed: int | None = None) -> None:
        self._rng = random.Random(seed)
        self._lock = threading.Lock()
        self._topic: str | None = None
        self._last_user: str | None = None
        self._last_action: str | None = None
        self._greeted = False
        self._topic_level = 0
        self._last_fact: str | None = None

    def respond(self, text: str) -> str:
        """Выбирает короткую реплику по смыслу услышанного."""
        clean = normalize(text)
        if not clean:
            return self.pick("silence")
        words = clean.split()
        if re.search(r"\bпривет|здравств|добрый (день|утро|вечер)", clean):
            self._greeted = True
            return self.pick("greeting")
        if re.search(r"\bспасибо|благодарю", clean):
            return self.pick("thanks")
        if re.search(r"\bпока|до свидан|до встреч|увидимся", clean):
            self._greeted = False
            return self.pick("goodbye")
        if len(words) == 1 and words[0] in {"да", "ага", "угу", "ок", "готово"}:
            return self.pick("ack")
        if re.search(r"повтори|ещё раз|еще раз|что ты сказала", clean):
            return self.pick("repeat")
        if any(word in _TOPIC_STOP for word in words):
            self._topic = None
            return self.pick("cancel")
        if any(word.startswith("как дела") for word in (clean,)) or clean in {
            "как ты",
            "как поживаешь",
        }:
            return self.pick("mood")
        # Не запоминаем here: тему сохраняет fact_for(), иначе уточнение
        # «конкретный вид» перезаписало бы предыдущую тему.
        self._remember(text)
        return self.pick("generic")

    def _remember(self, text: str) -> None:
        clean = normalize(text)
        topic_keyword = find_topic(clean)
        if topic_keyword:
            self._topic = topic_keyword
            self._topic_level = 0
            self._last_fact = None
            self._last_user = text.strip()
            return
        words = clean.split()
        stop = {"пятниц", "расскажи", "что", "как", "кто", "какой", "какая", "мне"}
        content = [word for word in words if word not in stop]
        if len(content) < 2:
            return
        self._topic = " ".join(content[:6])
        self._topic_level = 0
        self._last_fact = None
        self._last_user = text.strip()

    def fact_for(self, text: str) -> str | None:
        """Локальный факт только если в фразе есть известная тема."""
        clean = normalize(text)
        topic = find_topic(clean)
        if topic is None:
            # Новая фраза без темы НЕ должна отвечать старой темой.
            # Явное уточнение обрабатывает follow_up().
            return None
        is_followup = bool(self._topic) and (
            topic_key(topic) == topic_key(self._topic)
        )
        level = self._topic_level if is_followup else 0
        if is_followup:
            level += 1
        fact = get_fact(topic, level)
        if fact is None:
            return None
        if fact == self._last_fact:
            fact = get_fact(topic, level + 1)
            if fact is None:
                return None
            level += 1
        self._topic = topic
        self._topic_level = level
        self._last_fact = fact
        return fact

    def follow_up(self, text: str) -> str | None:
        """Уточнение по последней теме без обращения к ИИ."""
        clean = normalize(text)
        if not clean or not self._topic:
            return None
        words = clean.split()
        if has_enough_topic(clean) and not any(
            word in _FOLLOWUP_WORDS for word in words
        ):
            return None
        return self.fact_for(self._topic)

    def is_followup(self, text: str) -> bool:
        """Похоже на уточнение по последней теме, а не новый вопрос."""
        if not self._topic:
            return False
        clean = normalize(text)
        words = clean.split()
        markers = {
            "конкрет",
            "вид",
            "пород",
            "тип",
            "пример",
            "друг",
            "ещё",
            "еще",
            "этот",
            "эта",
            "его",
            "ее",
            "их",
            "подробнее",
        }
        return any(word.startswith(tuple(markers)) for word in words)

    def note_action(self, action: str) -> None:
        with self._lock:
            self._last_action = action

    def undo_action(self) -> str | None:
        with self._lock:
            action = self._last_action
            self._last_action = None
        return action

    @property
    def topic(self) -> str | None:
        with self._lock:
            return self._topic

    def pick(self, kind: str) -> str:
        variants = LINES.get(kind)
        if not variants:
            return ""
        with self._lock:
            return self._rng.choice(variants)


_PRONOUN_FOLLOWUP = {"его", "ее", "их", "этот", "эта", "эти", "тот", "та", "той"}


def has_enough_topic(clean: str) -> bool:
    words = clean.split()
    if any(word in _PRONOUN_FOLLOWUP for word in words):
        return False
    return sum(
        1
        for word in words
        if len(word) > 2 and word not in {"пятниц", "давай", "ещё", "еще", "про"}
    ) >= 2


LINES = {
    "greeting": [
        "Привет! Я Пятница, чем помочь?",
        "Здравствуйте! Слушаю вас.",
        "Привет-привет. Давайте разберёмся, что нужно.",
    ],
    "thanks": [
        "Рада была помочь.",
        "Пожалуйста, обращайтесь.",
        "Не за что! Если что — я рядом.",
    ],
    "goodbye": [
        "До встречи!",
        "Пока! Если понадоблюсь — позовите.",
        "Удачи, я на связи.",
    ],
    "ack": ["Да, поняла.", "Хорошо.", "Принято."],
    "repeat": ["Конечно, повторяю.", "Ещё раз, пожалуйста — слушаю.", "Повторяю."],
    "cancel": ["Отменяю.", "Хорошо, отменила.", "Готово, больше не делаю."],
    "mood": [
        "Всё отлично, я на связи и готова помочь.",
        "Работаю бодро, спасибо! Что интересного?",
        "У меня всё хорошо. А у вас?",
    ],
    "silence": ["Повторите, пожалуйста, я не расслышала."],
    "generic": [
        "Слушаю.",
        "Да, я тут.",
        "Поняла, продолжайте.",
    ],
}
