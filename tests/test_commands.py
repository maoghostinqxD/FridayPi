"""Команды Friday: время, дата, ютуб, блокнот, проводник, погода,
протокол, «спроси», «забудь контекст»."""

from datetime import datetime, timedelta

import pytest

from commands import CommandRouter, format_date, format_time, plural
from memory import FactStore, Memory
from protocols import ProtocolRecorder
from timers import TimerManager

NOW = datetime(2026, 12, 7, 14, 5, 0)


@pytest.fixture
def opened():
    return []


@pytest.fixture
def router(config, opened):
    memory = Memory(config.memory_file)
    protocols = ProtocolRecorder(config.protocol_dir, clock=lambda: NOW)
    return CommandRouter(
        config,
        memory,
        protocols,
        url_opener=opened.append,
        path_opener=opened.append,
        app_opener=lambda kind: opened.append(f"app:{kind}") or True,
        now=lambda: NOW,
        http_get=lambda url: "Москва: ясно, +2°C",
    )


def make_router(
    config,
    opened,
    resolver=None,
    volume=None,
    timers=None,
    facts=None,
    knowledge=None,
    music=None,
    reporter=None,
    controller=None,
):
    """Роутер с подставными ИИ, громкостью, таймерами, фактами и музыкой."""
    return CommandRouter(
        config,
        Memory(config.memory_file),
        ProtocolRecorder(config.protocol_dir, clock=lambda: NOW),
        url_opener=opened.append,
        path_opener=opened.append,
        app_opener=lambda kind: True,
        now=lambda: NOW,
        http_get=lambda url: "Москва: ясно, +2°C",
        ai_resolver=resolver,
        volume=volume,
        timers=timers,
        facts=facts,
        knowledge=knowledge,
        music=music,
        reporter=reporter,
        controller=controller,
    )


class FakeVolume:
    def __init__(self, level: int = 50) -> None:
        self.level = level
        self.calls = []

    def get(self):
        return self.level

    def set(self, value):
        self.level = value
        self.calls.append(("set", value))
        return True

    def change(self, delta):
        self.level = max(0, min(100, self.level + delta))
        self.calls.append(("change", delta))
        return self.level

    def mute(self, muted=True):
        self.calls.append(("mute", muted))
        return True


class FakeMusic:
    def __init__(self, video_url=None, song_url=None) -> None:
        self.calls = []
        self.video_url = video_url
        self.song_url = song_url

    def _call(self, name):
        self.calls.append(name)
        return name

    def resolve_video(self, query):
        self.calls.append(("resolve_video", query))
        return self.video_url

    def resolve_song(self, query):
        self.calls.append(("resolve_song", query))
        return self.song_url

    def play_stream(self, url):
        self.calls.append(("play_stream", url))
        return True

    def play_music(self):
        return self._call("music")

    def play_radio(self):
        return self._call("radio")

    def pause(self):
        return self._call("pause")

    def resume(self):
        return self._call("resume")

    def next(self):
        return self._call("next")

    def stop(self):
        return self._call("stop")


def test_plural() -> None:
    assert plural(1, "час", "часа", "часов") == "час"
    assert plural(2, "час", "часа", "часов") == "часа"
    assert plural(5, "час", "часа", "часов") == "часов"
    assert plural(11, "час", "часа", "часов") == "часов"
    assert plural(21, "час", "часа", "часов") == "час"


def test_time(router) -> None:
    result = router.handle("время")
    assert result.handled
    assert result.spoken == "Сейчас 14 часов 5 минут."


def test_time_phrase(router) -> None:
    assert router.handle("который час").spoken == format_time(NOW)


def test_date(router) -> None:
    result = router.handle("дата")
    assert result.spoken == "Сегодня понедельник, 7 декабря 2026 года."
    assert result.spoken == format_date(NOW)


def test_youtube(router, opened) -> None:
    result = router.handle("ютуб котики")
    assert result.handled
    assert opened and "youtube.com/results?search_query=" in opened[-1]
    assert "котики" in result.spoken


def test_youtube_without_query(router, opened) -> None:
    router.handle("ютуб")
    assert opened[-1] == "https://www.youtube.com"


def test_open_site(router, opened) -> None:
    result = router.handle("открой ютуб")
    assert result.handled
    assert opened[-1] == "https://www.youtube.com"
    assert "ютуб" in result.spoken


def test_open_site_with_filler(router, opened) -> None:
    result = router.handle("открой сайт гитхаб")
    assert result.handled
    assert opened[-1] == "https://github.com"


def test_open_domain(router, opened) -> None:
    result = router.handle("открой example.com")
    assert result.handled
    assert opened[-1] == "https://example.com"


def test_open_program(router, opened) -> None:
    result = router.handle("запусти калькулятор")
    assert result.handled
    assert opened[-1] == "app:calculator"
    assert "Запускаю" in result.spoken


def test_open_without_target(router) -> None:
    assert router.handle("открой").spoken == "Что открыть?"


def test_open_unknown(router) -> None:
    result = router.handle("открой что-нибудь")
    assert result.handled
    assert "Не знаю" in result.spoken


def test_open_site_ai_fallback(config, opened) -> None:
    router = make_router(
        config, opened, lambda query: "https://ru.wikipedia.org/wiki/Марс"
    )
    result = router.handle("открой марс")
    assert result.handled
    assert opened[-1] == "https://ru.wikipedia.org/wiki/Марс"
    assert "Открываю" in result.spoken


def test_open_site_ai_fallback_without_url(config, opened) -> None:
    router = make_router(config, opened, lambda query: None)
    result = router.handle("открой марс")
    assert "Не знаю" in result.spoken
    assert opened == []


def test_open_site_local_does_not_ask_ai(config, opened) -> None:
    def resolver(query):
        raise AssertionError("ИИ не должен вызываться для известного сайта")

    router = make_router(config, opened, resolver)
    assert router.handle("открой ютуб").handled
    assert opened[-1] == "https://www.youtube.com"


def test_open_site_ai_error(config, opened) -> None:
    def resolver(query):
        raise RuntimeError("нет связи")

    result = make_router(config, opened, resolver).handle("открой марс")
    assert "Не получилось" in result.spoken


def test_notepad(router, config, opened) -> None:
    result = router.handle("блокнот")
    assert result.handled
    assert config.notes_file.is_file()
    assert opened[-1] == config.notes_file


def test_explorer(router, config, opened) -> None:
    router.handle("проводник")
    assert opened[-1] == config.project_dir


def test_weather(router) -> None:
    result = router.handle("погода Москва")
    assert result.spoken == "Погода: Москва: ясно, +2°C"


def test_weather_failure(config) -> None:
    def boom(url: str) -> str:
        raise OSError("нет сети")

    router = CommandRouter(
        config,
        Memory(config.memory_file),
        ProtocolRecorder(config.protocol_dir),
        url_opener=lambda url: None,
        path_opener=lambda path: None,
        http_get=boom,
    )
    assert router.handle("погода").spoken == "Не удалось узнать погоду."


def test_weather_url(config) -> None:
    captured = {}

    def fake_get(url: str) -> str:
        captured["url"] = url
        return "ок"

    router = CommandRouter(
        config,
        Memory(config.memory_file),
        ProtocolRecorder(config.protocol_dir),
        url_opener=lambda url: None,
        path_opener=lambda path: None,
        http_get=fake_get,
    )
    router.handle("погода Санкт-Петербург")
    assert "https://wttr.in/" in captured["url"]
    assert "lang=ru" in captured["url"]
    assert "Санкт" not in captured["url"]  # город обязан быть URL-энкоднут


def test_protocol_toggle(router) -> None:
    first = router.handle("протокол")
    assert "включён" in first.spoken
    second = router.handle("протокол")
    assert "выключен" in second.spoken


def test_forget_context(router) -> None:
    router.memory.add("user", "привет")
    result = router.handle("забудь контекст")
    assert result.handled
    assert router.memory.messages == []


def test_ask(router) -> None:
    result = router.handle("спроси кто ты")
    assert result.handled
    assert result.ai_query == "кто ты"
    assert result.spoken is None


def test_ask_without_question(router) -> None:
    assert router.handle("спроси").spoken == "Что спросить?"


def test_stop_command(router) -> None:
    result = router.handle("стоп")
    assert result.handled
    assert result.spoken is None


def test_unknown(router) -> None:
    result = router.handle("абракадабра")
    assert not result.handled
    assert result.spoken is None
    assert result.ai_query is None


def test_volume_up(config, opened) -> None:
    volume = FakeVolume(50)
    result = make_router(config, opened, volume=volume).handle("громче")
    assert result.spoken == "Громкость: 60%."
    assert volume.calls == [("change", 10)]


def test_volume_set_by_words(config, opened) -> None:
    volume = FakeVolume()
    result = make_router(config, opened, volume=volume).handle(
        "громкость пятьдесят"
    )
    assert result.spoken == "Громкость: 50%."
    assert volume.calls == [("set", 50)]


def test_volume_query(config, opened) -> None:
    result = make_router(config, opened, volume=FakeVolume(33)).handle(
        "какая громкость"
    )
    assert result.spoken == "Громкость: 33%."


def test_volume_mute_does_not_open_program(config, opened) -> None:
    volume = FakeVolume()
    result = make_router(config, opened, volume=volume).handle("выключи звук")
    assert result.spoken == "Звук выключен."
    assert opened == []
    assert volume.calls == [("mute", True)]


def test_timer_set(config, opened) -> None:
    timers = TimerManager(clock=lambda: NOW)
    result = make_router(config, opened, timers=timers).handle(
        "таймер на 10 минут"
    )
    assert "10 минут" in result.spoken
    assert timers.list("timer")[0].due == NOW + timedelta(minutes=10)


def test_alarm_set(config, opened) -> None:
    timers = TimerManager(clock=lambda: NOW)
    result = make_router(config, opened, timers=timers).handle(
        "будильник на 7:30"
    )
    assert "07:30" in result.spoken
    assert len(timers.list("alarm")) == 1


def test_timer_list_and_cancel(config, opened) -> None:
    timers = TimerManager(clock=lambda: NOW)
    router = make_router(config, opened, timers=timers)
    router.handle("таймер на 5 минут")
    assert "Таймеры:" in router.handle("таймеры").spoken
    assert "Отменила" in router.handle("отмени таймер").spoken
    assert timers.list("timer") == []


def test_reminder_command(config, opened) -> None:
    timers = TimerManager(clock=lambda: NOW)
    result = make_router(config, opened, timers=timers).handle(
        "напомни через 10 минут купить хлеб"
    )
    assert "Напомню" in result.spoken
    items = timers.list("reminder")
    assert len(items) == 1
    assert "хлеб" in items[0].label


def test_reminder_needs_duration(config, opened) -> None:
    timers = TimerManager(clock=lambda: NOW)
    result = make_router(config, opened, timers=timers).handle("напомни")
    assert "Скажите" in result.spoken


def test_system_status(config, opened) -> None:
    class FakeReporter:
        def report(self):
            return "Платформа: Linux. Память: 200 мегабайт."

        def cpu_temperature(self):
            return 45.0

        def memory_mb(self):
            return 200

        def ip_address(self):
            return "192.168.0.10"

    result = make_router(config, opened, reporter=FakeReporter()).handle("статус")
    assert "Платформа" in result.spoken


def test_system_temperature(config, opened) -> None:
    class FakeReporter:
        def report(self):
            return "статус"

        def cpu_temperature(self):
            return 51.0

        def memory_mb(self):
            return 100

        def ip_address(self):
            return None

    result = make_router(config, opened, reporter=FakeReporter()).handle(
        "какая температура"
    )
    assert "51 градусов" in result.spoken


def test_identity_commands(config, opened) -> None:
    router = make_router(config, opened)
    assert "time" not in router.handle("что умеешь").spoken
    assert "умею" in router.handle("что умеешь").spoken
    assert "Friday" in router.handle("кто ты").spoken
    assert "Пятница" in router.handle("как тебя зовут").spoken


def test_local_greeting(config, opened) -> None:
    result = make_router(config, opened).handle("привет")
    assert "Пятниц" in result.spoken
    assert result.ai_query is None


def test_reboot_confirmation(config, opened) -> None:
    class FakeController:
        def __init__(self):
            self.calls = []

        def reboot(self):
            self.calls.append("reboot")
            return True

        def shutdown(self):
            self.calls.append("shutdown")
            return True

    controller = FakeController()
    router = make_router(config, opened, controller=controller)
    first = router.handle("перезагрузись")
    assert "точно" in first.spoken
    assert controller.calls == []

    second = router.handle("перезагрузись точно")
    assert "Перезагружаюсь" in second.spoken
    assert controller.calls == ["reboot"]


def test_remember_list_and_forget_facts(config, opened) -> None:
    facts = FactStore(config.facts_file)
    router = make_router(config, opened, facts=facts)
    assert router.handle("запомни, что меня зовут Артём").spoken == "Запомнила."
    assert facts.all() == ["меня зовут Артём"]
    assert "Артём" in router.handle("что ты помнишь").spoken
    assert router.handle("забудь факты").spoken == "Забыла все факты."
    assert facts.all() == []


def test_knowledge_answer(config, opened) -> None:
    router = make_router(
        config, opened, knowledge=lambda query: "Чай — напиток из листьев."
    )
    # «Чай» есть в локальной базе — Википедию не дёргаем, ответ даёт facts_base.
    result = router.handle("расскажи про чай")
    assert not result.handled


def test_knowledge_answer_unknown_topic(config, opened) -> None:
    router = make_router(
        config, opened, knowledge=lambda query: "Кванты — это частицы."
    )
    result = router.handle("расскажи про кванты")
    assert result.handled
    assert result.spoken == "Кванты — это частицы."


def test_knowledge_skips_context_pronoun(config, opened) -> None:
    calls = []
    router = make_router(
        config, opened, knowledge=lambda query: calls.append(query) or "нечто"
    )
    result = router.handle("расскажи про его вид")
    assert calls == []
    assert not result.handled


def test_knowledge_falls_back_when_empty(config, opened) -> None:
    router = make_router(config, opened, knowledge=lambda query: None)
    assert not router.handle("что такое марс").handled


def test_music_commands(config, opened) -> None:
    music = FakeMusic()
    router = make_router(config, opened, music=music)
    for phrase in (
        "включи музыку",
        "включи радио",
        "пауза",
        "следующий трек",
        "выключи музыку",
    ):
        assert router.handle(phrase).handled
    assert music.calls == ["music", "radio", "pause", "next", "stop"]


def test_plain_stop_is_not_music(config, opened) -> None:
    music = FakeMusic()
    result = make_router(config, opened, music=music).handle("стоп")
    assert music.calls == []
    assert result.handled and result.spoken is None


def test_music_video_search(config, opened) -> None:
    music = FakeMusic()
    result = make_router(config, opened, music=music).handle(
        "включи видео я в зоопарке"
    )
    assert result.handled
    assert opened[-1].startswith("https://www.youtube.com/results?search_query=")
    assert music.calls == [("resolve_video", "я в зоопарке")]


def test_music_song_search(config, opened) -> None:
    music = FakeMusic()
    result = make_router(config, opened, music=music).handle(
        "включи песню блэк ин бэк"
    )
    assert result.handled
    assert opened[-1].startswith("https://soundcloud.com/search?q=")
    assert music.calls == [("resolve_song", "блэк ин бэк")]


def test_music_generic_search(config, opened) -> None:
    music = FakeMusic()
    make_router(config, opened, music=music).handle("включи блэк ин бэк")
    assert "soundcloud.com/search" in opened[-1]
    assert music.calls == [("resolve_song", "блэк ин бэк")]


def test_music_video_resolved(config, opened) -> None:
    music = FakeMusic(video_url="https://www.youtube.com/watch?v=abc")
    result = make_router(config, opened, music=music).handle(
        "включи видео я в зоопарке"
    )
    assert opened[-1] == "https://www.youtube.com/watch?v=abc&autoplay=1"
    assert "Включаю видео" in result.spoken


def test_music_song_resolved(config, opened) -> None:
    music = FakeMusic(song_url="https://stream.example/audio")
    result = make_router(config, opened, music=music).handle(
        "включи песню блэк ин бэк"
    )
    assert ("play_stream", "https://stream.example/audio") in music.calls
    assert opened == []
    assert "Включаю песню" in result.spoken


def test_music_known_site_not_hijacked(config, opened) -> None:
    music = FakeMusic()
    make_router(config, opened, music=music).handle("включи ютуб")
    assert opened[-1] == "https://www.youtube.com"
    assert music.calls == []


def test_music_local_and_radio(config, opened) -> None:
    music = FakeMusic()
    router = make_router(config, opened, music=music)
    router.handle("включи музыку")
    router.handle("включи радио")
    assert music.calls == ["music", "radio"]
