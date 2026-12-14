"""Тесты локального ассистента (без ИИ)."""

from datetime import datetime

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
        config, memory, protocols,
        now=lambda: NOW, http_get=lambda url: '-8°C небольшой',
    )
    return Assistant(
        config, TTS(config), memory, protocols, router,
        conversation=Conversation(seed=42),
    )


def test_requires_wake_word(config):
    assert make_assistant(config).process("сколько времени") is None


def test_wake_word_only(config):
    assert make_assistant(config).process("пятница") == "Слушаю."


def test_time(config):
    assert make_assistant(config).process("пятница, время") == "Сейчас 14 часов 5 минут."


def test_time_variants(config):
    a = make_assistant(config)
    for phrase in ("сколько время", "сколько времени", "который час", "что время"):
        assert a.process(f"пятница, {phrase}").startswith("Сейчас")


def test_unknown_is_honest(config):
    answer = make_assistant(config).process("пятница, что такое кванты")
    assert "не знаю" in answer.lower()


def test_stop(config):
    assert make_assistant(config).process("пятница, стоп") is None


def test_repeat(config):
    a = make_assistant(config)
    first = a.process("пятница, время")
    assert a.process("пятница, повтори") == first


def test_mute(config):
    a = make_assistant(config)
    answer = a.process("пятница, выключи микрофон")
    assert "выключен" in answer.lower()
    assert a.process("пятница, привет") is None
    assert "включён" in a.process("пятница, включи микрофон").lower()


def test_tea_then_time(config):
    a = make_assistant(config)
    a.process("пятница, расскажи про чай")
    answer = a.process("пятница, время")
    assert "сейчас" in answer.lower() and "чай" not in answer.lower()


def test_tea_then_variant(config):
    a = make_assistant(config)
    a.process("пятница, расскажи про чай")
    answer = a.process("пятница, расскажи про конкретный вид")
    assert "чай" in answer.lower() or "зелёный" in answer.lower()
    assert "спорт" not in answer.lower()
