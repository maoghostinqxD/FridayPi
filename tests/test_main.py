"""Главный цикл: без wake word молчим, с ним выполняем команду."""

from datetime import datetime

import dataclasses
import time

import pytest

from ai import OllamaAI
from commands import CommandRouter
from config import Config
from conversation import Conversation
from main import Assistant
from memory import Memory
from protocols import ProtocolRecorder
from tts import TTS

NOW = datetime(2026, 12, 7, 14, 5, 0)


def make_assistant(config) -> Assistant:
    memory = Memory(config.memory_file)
    protocols = ProtocolRecorder(config.protocol_dir, clock=lambda: NOW)
    router = CommandRouter(
        config,
        memory,
        protocols,
        url_opener=lambda url: None,
        path_opener=lambda path: None,
        now=lambda: NOW,
        http_get=lambda url: "ясно",
    )
    return Assistant(
        config, TTS(config), memory, protocols, router, OllamaAI(config),
        conversation=Conversation(seed=42),
    )


def test_requires_wake_word(config) -> None:
    assert make_assistant(config).process("сколько времени") is None


def test_wake_word_only(config) -> None:
    assert make_assistant(config).process("пятница") == "Слушаю."


def test_command_with_wake_word(config) -> None:
    answer = make_assistant(config).process("пятница, время")
    assert answer == "Сейчас 14 часов 5 минут."


def test_time_variants_are_local(config) -> None:
    assistant = make_assistant(config)
    for phrase in (
        "пятница, сколько время",
        "пятница, сколько времени",
        "пятница, который час",
        "пятница, что время",
    ):
        answer = assistant.process(phrase)
        assert answer and answer.startswith("Сейчас"), phrase



def test_ai_disabled(config) -> None:
    answer = make_assistant(config).process("пятница, спроси кто ты")
    assert "ИИ выключен" in answer


def test_stop_with_wake_word(config) -> None:
    assert make_assistant(config).process("пятница, стоп") is None


class FakeListener:
    def __init__(self, phrases):
        self.phrases = list(phrases)
        self.started = False
        self.stopped = False
        self.waited = False

    def start(self):
        self.started = True

    def wait_ready(self, timeout=None):
        self.waited = True

    def stop(self):
        self.stopped = True

    def flush(self):
        pass

    def next_text(self, timeout=None):
        if self.phrases:
            return self.phrases.pop(0)
        raise KeyboardInterrupt


class FakeUI:
    def __init__(self, assistant):
        self.assistant = assistant
        self.heard_texts = []
        self.answers = []
        self.banner_voice = None

    def banner(self, voice=False):
        self.banner_voice = voice

    def heard(self, text):
        self.heard_texts.append(text)

    def process_animated(self, phrase, action=None):
        return action() if action is not None else self.assistant.process(phrase)

    def answer(self, text):
        self.answers.append(text)

    def status(self, text):
        pass


def test_voice_mode_uses_ui_and_follow_up(config) -> None:
    assistant = make_assistant(config)
    listener = FakeListener(["пятница, время", "дата", ""])
    assistant.listener = listener
    ui = FakeUI(assistant)
    spoken = []
    assistant.speak = lambda text: spoken.append(text)

    with pytest.raises(KeyboardInterrupt):
        assistant.run_voice(ui=ui)

    assert listener.started and listener.stopped
    assert listener.waited
    assert ui.banner_voice is True
    assert ui.heard_texts == ["пятница, время", "дата"]
    assert len(ui.answers) == 2
    assert ui.answers[0].startswith("Сейчас")
    assert spoken == ui.answers


def test_voice_mode_ignores_speech_without_wake(config) -> None:
    config = dataclasses.replace(config, follow_up_seconds=0)
    assistant = make_assistant(config)
    assistant.listener = FakeListener(["без имени", ""])
    ui = FakeUI(assistant)

    with pytest.raises(KeyboardInterrupt):
        assistant.run_voice(ui=ui)

    assert ui.heard_texts == []
    assert ui.answers == []


def test_streaming_ai_speaks_sentences(config) -> None:
    assistant = make_assistant(config)

    class FakeStreamingAI:
        enabled = True

        def ask_stream(self, messages, extra_system=None):
            yield "Первое предложение. "
            yield "Второе"

        def ask(self, messages, extra_system=None):
            raise AssertionError("ask не должен вызываться при стриминге")

    assistant.ai = FakeStreamingAI()
    spoken = []

    def sink(sentence):
        spoken.append(sentence)
        return True

    answer = assistant._ask_ai_streaming("вопрос", sink)
    assert answer == "Первое предложение. Второе"
    assert spoken == ["Первое предложение.", "Второе"]
    assert assistant.memory.messages[-1] == {
        "role": "assistant",
        "content": answer,
    }


def test_repeat_last_answer(config) -> None:
    assistant = make_assistant(config)
    first = assistant.process("пятница, время")
    assert assistant.process("пятница, повтори") == first


def test_time_after_topic_does_not_reuse_it(config) -> None:
    assistant = make_assistant(config)
    assistant.process("пятница, расскажи про чай")
    answer = assistant.process("пятница, время")
    assert "сейчас" in answer.lower() and "чай" not in answer.lower()


def test_specific_variant_uses_last_topic(config) -> None:
    assistant = make_assistant(config)
    assistant.process("пятница, расскажи про чай")
    answer = assistant.process("пятница, расскажи про конкретный вид")
    assert "чай" in answer.lower() or "зелёный" in answer.lower()
    assert "спорт" not in answer.lower()


def test_repeat_when_nothing_said(config) -> None:
    answer = make_assistant(config).process("пятница, повтори")
    assert "ничего" in answer


def test_mute_sets_deadline(config) -> None:
    assistant = make_assistant(config)
    assistant.listener = FakeListener([])
    message = assistant.process("пятница, помолчи 1 минуту")
    assert message.startswith("Молчу")
    assert assistant.muted_until > time.monotonic()


def test_mute_ignores_voice_until_wake(config) -> None:
    assistant = make_assistant(config)
    assistant.listener = FakeListener(
        ["пятница, помолчи 1 минуту", "без имени", "пятница, время"]
    )
    ui = FakeUI(assistant)
    spoken = []
    assistant.speak = lambda text: spoken.append(text)

    with pytest.raises(KeyboardInterrupt):
        assistant.run_voice(ui=ui)

    assert ui.heard_texts == ["пятница, помолчи 1 минуту", "пятница, время"]
    assert any("Молчу" in item for item in spoken)
