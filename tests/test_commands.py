"""Тесты локальных команд Friday."""

from datetime import datetime

from commands import CommandRouter, format_date, format_time
from memory import Memory
from protocols import ProtocolRecorder
from timers import TimerManager

NOW = datetime(2026, 12, 7, 14, 5, 0)


def make_router(config, volume=None, timers=None, facts=None, reporter=None, controller=None):
    return CommandRouter(
        config,
        Memory(config.memory_file),
        ProtocolRecorder(config.protocol_dir, clock=lambda: NOW),
        now=lambda: NOW,
        http_get=lambda url: '-8°C небольшой',
        volume=volume,
        timers=timers,
        facts=facts,
        reporter=reporter,
        controller=controller,
    )


def test_time(config):
    assert make_router(config).handle("время").spoken == "Сейчас 14 часов 5 минут."


def test_time_variants(config):
    router = make_router(config)
    for phrase in ("сколько времени", "сколько время", "который час", "что время"):
        assert router.handle(phrase).spoken == format_time(NOW)


def test_date(config):
    result = make_router(config).handle("дата")
    assert result.spoken == format_date(NOW)


def test_weather(config):
    result = make_router(config).handle("погода Кемерово")
    assert "минус 8 градусов" in result.spoken
    assert "небольшой" in result.spoken


def test_weather_failure(config):
    router = CommandRouter(
        config, Memory(config.memory_file), ProtocolRecorder(config.protocol_dir),
        http_get=lambda url: (_ for _ in ()).throw(OSError("нет сети")),
    )
    assert router.handle("погода").spoken == "Не удалось узнать погоду."


def test_protocol_toggle(config):
    router = make_router(config)
    assert "включён" in router.handle("протокол").spoken
    assert "выключен" in router.handle("протокол").spoken


def test_forget_context(config):
    router = make_router(config)
    router.memory.add("user", "привет")
    assert router.handle("забудь контекст").spoken == "Контекст забыт."
    assert router.memory.messages == []


def test_ask(config):
    assert "не знаю" in make_router(config).handle("спроси кто ты").spoken.lower()


def test_stop(config):
    assert make_router(config).handle("стоп").spoken is None


def test_unknown_is_honest(config):
    answer = make_router(config).handle("что такое кванты").spoken
    assert "не знаю" in answer.lower()


def test_capabilities(config):
    assert "умею" in make_router(config).handle("что умеешь").spoken


def test_identity(config):
    assert "Friday" in make_router(config).handle("кто ты").spoken


def test_greeting(config):
    assert "Привет" in make_router(config).handle("привет").spoken


def test_volume_up(config):
    class FakeVolume:
        def __init__(self): self.level = 50
        def change(self, delta): self.level += delta; return self.level
        def get(self): return self.level
        def set(self, value): self.level = value; return True
        def mute(self, muted): return True

    volume = FakeVolume()
    result = make_router(config, volume=volume).handle("громче")
    assert result.spoken == "Громкость: 60%."


def test_timer(config):
    timers = TimerManager(clock=lambda: NOW)
    result = make_router(config, timers=timers).handle("таймер на 10 минут")
    assert "поставлен" in result.spoken
    assert len(timers.list("timer")) == 1


def test_reminder(config):
    timers = TimerManager(clock=lambda: NOW)
    result = make_router(config, timers=timers).handle("напомни через 10 минут купить хлеб")
    assert "Напомню" in result.spoken
    assert timers.list("reminder")


def test_facts(config):
    from memory import FactStore
    facts = FactStore(config.facts_file)
    router = make_router(config, facts=facts)
    assert router.handle("запомни, что меня зовут Артём").spoken == "Запомнила."
    assert "зовут" in router.handle("что ты помнишь").spoken
