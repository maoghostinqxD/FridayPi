"""Команды Friday: ютуб, блокнот, проводник, время, дата, погода,
протокол, «спроси» и «забудь контекст»."""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from audio import normalize
from config import Config
from conversation import Conversation
from facts_base import find_topic
from knowledge import wikipedia_answer
from memory import FactStore, Memory
from music import (
    MusicPlayer,
    soundcloud_search_url,
    with_autoplay,
    youtube_search_url,
)
from numerals import parse_duration, parse_number, plural
from protocols import ProtocolRecorder
from system import SystemController, SystemReporter
from timers import TimerManager, format_duration, parse_alarm_time
from volume import VolumeController

logger = logging.getLogger(__name__)

MONTHS_GENITIVE = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)

WEEKDAYS = (
    "понедельник",
    "вторник",
    "среда",
    "четверг",
    "пятница",
    "суббота",
    "воскресенье",
)

WEATHER_TEMPLATE = "%l: %c, %t, ощущается как %f, ветер %w"

SITES = {
    "ютуб": "https://www.youtube.com",
    "ютьюб": "https://www.youtube.com",
    "youtube": "https://www.youtube.com",
    "вк": "https://vk.com",
    "вконтакте": "https://vk.com",
    "телеграм": "https://web.telegram.org",
    "telegram": "https://web.telegram.org",
    "гитхаб": "https://github.com",
    "github": "https://github.com",
    "гугл": "https://www.google.com",
    "google": "https://www.google.com",
    "яндекс": "https://ya.ru",
    "yandex": "https://ya.ru",
    "википедия": "https://ru.wikipedia.org",
    "wikipedia": "https://ru.wikipedia.org",
    "почта": "https://mail.ru",
}

PROGRAMS = {
    "проводник": "explorer",
    "файлы": "explorer",
    "папка": "explorer",
    "папку": "explorer",
    "блокнот": "notepad",
    "заметки": "notepad",
    "калькулятор": "calculator",
    "браузер": "browser",
}

_OPEN_FILLERS = {
    "сайт",
    "сайта",
    "страницу",
    "страница",
    "программу",
    "программа",
    "приложение",
}

_KNOWLEDGE_PREFIXES = (
    "расскажи про ",
    "расскажи о ",
    "расскажи об ",
    "что такое ",
    "кто такой ",
    "кто такая ",
    "кто такие ",
    "объясни ",
)

_CONTEXT_WORDS = {
    "его",
    "ее",
    "их",
    "это",
    "этот",
    "эта",
    "эти",
    "тот",
    "та",
    "той",
    "того",
    "ей",
    "ему",
}

_MUSIC_RESERVED = (
    "таймер",
    "будильник",
    "громкость",
    "звук",
    "протокол",
    "погод",
    "врем",
    "дат",
    "стоп",
)


def format_time(moment: datetime) -> str:
    return (
        f"Сейчас {moment.hour} "
        f"{plural(moment.hour, 'час', 'часа', 'часов')} "
        f"{moment.minute} "
        f"{plural(moment.minute, 'минута', 'минуты', 'минут')}."
    )


def format_date(moment: datetime) -> str:
    return (
        f"Сегодня {WEEKDAYS[moment.weekday()]}, {moment.day} "
        f"{MONTHS_GENITIVE[moment.month - 1]} {moment.year} года."
    )


def open_path(path: Path) -> None:
    """Открывает файл/папку средствами ОС (без собственного GUI)."""
    path = Path(path)
    if sys.platform.startswith("win"):
        if path.is_dir():
            subprocess.Popen(["explorer", str(path)])
        else:
            subprocess.Popen(["notepad", str(path)])
    else:
        subprocess.Popen(
            ["xdg-open", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def open_url(url: str, config: Config | None = None) -> bool:
    """Открывает ссылку, не блокируя ассистента (важно на Pi)."""
    if sys.platform.startswith("win"):
        return bool(webbrowser.open(url))
    preferred = config.browser_binary if config is not None else ""
    candidates = [preferred] if preferred else []
    candidates.extend(
        ("chromium-browser", "chromium", "firefox-esr", "firefox", "xdg-open")
    )
    for binary in candidates:
        if shutil.which(binary):
            try:
                subprocess.Popen(
                    [binary, url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
            except OSError:
                continue
    return False


def close_browser() -> bool:
    """Закрывает браузер, если он был открыт Friday."""
    try:
        if sys.platform.startswith("win"):
            subprocess.run(["taskkill", "/F", "/IM", "chrome.exe"], capture_output=True)
        else:
            subprocess.run(["pkill", "-f", "chromium"], capture_output=True)
            subprocess.run(["pkill", "-f", "firefox"], capture_output=True)
        return True
    except OSError:
        return False


def knowledge_has_local_topic(text: str) -> bool:
    """Тема есть в локальной базе — Википедию не дёргаем."""
    return find_topic(text) is not None


def _http_get(url: str, timeout: float = 10.0) -> str:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _spawn_first(candidates: list[str]) -> bool:
    """Запускает первую найденную программу из списка."""
    for candidate in candidates:
        binary = shutil.which(candidate)
        if binary:
            subprocess.Popen(
                [binary],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
    return False


def open_program(kind: str, config: Config) -> bool:
    """Запускает известную программу. True, если получилось."""
    if kind == "explorer":
        open_path(config.project_dir)
        return True
    if kind == "notepad":
        config.notes_file.parent.mkdir(parents=True, exist_ok=True)
        config.notes_file.touch(exist_ok=True)
        open_path(config.notes_file)
        return True
    if kind == "browser":
        return bool(open_url("https://www.google.com", config))
    if kind == "calculator":
        candidates = (
            ["calc"]
            if sys.platform.startswith("win")
            else ["gnome-calculator", "galculator", "kcalc"]
        )
        return _spawn_first(candidates)
    return False


@dataclass
class CommandResult:
    """Результат разбора команды.

    handled=False — команда не распознана (можно спросить ИИ).
    ai_query    — текст, который нужно отправить в ИИ.
    spoken      — готовая фраза для озвучки.
    """

    handled: bool = False
    spoken: str | None = None
    ai_query: str | None = None


class CommandRouter:
    def __init__(
        self,
        config: Config,
        memory: Memory,
        protocols: ProtocolRecorder,
        url_opener: Callable[[str], object] = open_url,
        path_opener: Callable[[Path], object] = open_path,
        now: Callable[[], datetime] = datetime.now,
        http_get: Callable[[str], str] = _http_get,
        app_opener: Callable[[str], bool] | None = None,
        ai_resolver: Callable[[str], str | None] | None = None,
        volume: VolumeController | None = None,
        timers: TimerManager | None = None,
        facts: FactStore | None = None,
        knowledge: Callable[[str], str | None] | None = None,
        music: MusicPlayer | None = None,
        reporter: SystemReporter | None = None,
        controller: SystemController | None = None,
        conversation: Conversation | None = None,
    ) -> None:
        self.config = config
        self.memory = memory
        self.protocols = protocols
        self.url_opener = url_opener or (lambda url: open_url(url, config))
        self.path_opener = path_opener
        self.now = now
        self.http_get = http_get
        self.app_opener = app_opener or (
            lambda kind: open_program(kind, config)
        )
        self.ai_resolver = ai_resolver
        self.volume = volume or VolumeController(config)
        self.timers = timers
        self.facts = facts
        self.knowledge = knowledge
        self.music = music or MusicPlayer(config)
        self.reporter = reporter or SystemReporter()
        self.controller = controller or SystemController()
        self.conversation = conversation
        self.capabilities = self._build_capabilities()

    @staticmethod
    def _starts_with(text: str, phrases: tuple[str, ...]) -> bool:
        return any(text == phrase or text.startswith(phrase + " ") for phrase in phrases)

    def handle(self, text: str) -> CommandResult:
        raw = (text or "").strip()
        clean = normalize(raw)
        if not clean:
            return CommandResult()
        words = clean.split()
        first = words[0]

        music_result = self._handle_music(words)
        if music_result is not None:
            return music_result

        identity_result = self._handle_identity(clean, words)
        if identity_result is not None:
            return identity_result

        system_result = self._handle_system(clean, words)
        if system_result is not None:
            return system_result

        if self.conversation is not None:
            self.conversation.note_action("последнюю команду")

        if first in {"стоп", "остановись"}:
            # Во время речи это перехватывает speak(); здесь просто молчим.
            return CommandResult(True, None)

        volume_result = self._handle_volume(words)
        if volume_result is not None:
            return volume_result

        timers_result = self._handle_timers(clean, words)
        if timers_result is not None:
            return timers_result

        facts_result = self._handle_facts(raw, words)
        if facts_result is not None:
            return facts_result

        # Википедия работает только как fallback для тем вне локальной базы.
        # fact_for() в main.py обрабатывает известные темы мгновенно.
        if not knowledge_has_local_topic(clean):
            knowledge_result = self._handle_knowledge(clean)
            if knowledge_result is not None:
                return knowledge_result

        if any(
            word in words
            for word in {"закрой", "выключи", "погаси", "close", "stop"}
        ) and any(
            word in words
            for word in {"ютуб", "браузер", "сайт", "видео", "youtube", "chrome"}
        ):
            return CommandResult(
                True,
                "Закрываю браузер." if close_browser() else "Не нашла браузер.",
            )

        if any(
            word in words
            for word in {"открой", "откройте", "запусти", "запустите", "включи", "включите", "open", "start", "launch"}
        ):
            parts = raw.split(maxsplit=1)
            target = self._strip_fillers(parts[1] if len(parts) > 1 else "")
            if not target:
                return CommandResult(True, "Что открыть?")
            return self._open_target(target)

        if self._starts_with(clean, ("время", "сколько времени", "который час")):
            return CommandResult(True, format_time(self.now()))

        if self._starts_with(
            clean, ("дата", "какое сегодня число", "какой сегодня день")
        ):
            return CommandResult(True, format_date(self.now()))

        if first in {"ютуб", "ютьюб", "youtube"}:
            query = " ".join(words[1:])
            url = "https://www.youtube.com"
            if query:
                url += "/results?search_query=" + urllib.parse.quote_plus(query)
            self.url_opener(url)
            suffix = f" по запросу «{query}»" if query else ""
            return CommandResult(True, f"Открываю YouTube{suffix}.")

        if first in {"блокнот", "заметки", "note"}:
            self.config.notes_file.parent.mkdir(parents=True, exist_ok=True)
            self.config.notes_file.touch(exist_ok=True)
            self.path_opener(self.config.notes_file)
            return CommandResult(True, "Открываю блокнот.")

        if first in {"проводник", "папка", "файлы", "explorer"}:
            self.path_opener(self.config.project_dir)
            return CommandResult(True, "Открываю проводник.")

        if first in {"погода", "weather"}:
            city = " ".join(words[1:]) or self.config.weather_city
            return CommandResult(True, self._weather(city))

        if first in {"протокол", "protocol"}:
            active, path = self.protocols.toggle()
            name = path.name if path else ""
            if active:
                return CommandResult(True, f"Протокол включён: {name}.")
            return CommandResult(True, f"Протокол выключен: {name}.")

        if self._starts_with(
            clean,
            (
                "забудь контекст",
                "забудь все",
                "забудь всё",
                "очисти память",
                "очисти контекст",
            ),
        ):
            self.memory.clear()
            return CommandResult(True, "Контекст забыт.")

        if first in {"спроси", "вопрос"}:
            query = " ".join(words[1:]).strip()
            if not query:
                return CommandResult(True, "Что спросить?")
            return CommandResult(True, ai_query=query)

        return CommandResult()

    @staticmethod
    def _strip_fillers(text: str) -> str:
        words = text.split()
        while words and normalize(words[0]) in _OPEN_FILLERS:
            words.pop(0)
        return " ".join(words).strip()

    def _open_target(self, target: str) -> CommandResult:
        norm = normalize(target)
        if not norm:
            return CommandResult(True, "Что открыть?")
        site = SITES.get(norm)
        if site:
            self.url_opener(site)
            return CommandResult(True, f"Открываю {target}.")
        program = PROGRAMS.get(norm)
        if program:
            if self.app_opener(program):
                return CommandResult(True, f"Запускаю {target}.")
            return CommandResult(True, f"Не нашёл программу «{target}».")
        url = self._as_url(target)
        if url:
            self.url_opener(url)
            return CommandResult(True, f"Открываю {url}.")
        if self.ai_resolver is not None:
            try:
                resolved = self.ai_resolver(target)
            except Exception as exc:  # noqa: BLE001
                logger.warning("ИИ не смог определить сайт: %s", exc)
                return CommandResult(
                    True, "Не получилось спросить ИИ, какой это сайт."
                )
            if resolved and resolved.startswith(("http://", "https://")):
                self.url_opener(resolved)
                return CommandResult(True, f"Открываю {resolved}.")
        return CommandResult(
            True,
            f"Не знаю, что открыть: «{target}». Скажите, например, «открой ютуб».",
        )

    @staticmethod
    def _as_url(target: str) -> str | None:
        text = target.strip().strip("«»\"'")
        if text.startswith(("http://", "https://")):
            return text
        if "." in text and " " not in text:
            return "https://" + text
        return None

    def _handle_music(self, words: list[str]) -> CommandResult | None:
        music_words = ("музык", "песн", "трек", "плеер")
        video_words = ("видео", "клип", "видос")
        has_music = any(word.startswith(music_words) for word in words)
        has_video = any(word.startswith(video_words) for word in words)
        has_radio = any(word.startswith("радио") for word in words)
        actions = {
            "пауза",
            "паузу",
            "продолжи",
            "продолжай",
            "возобнови",
            "играй",
            "следующий",
            "дальше",
        }
        has_action = any(word in actions for word in words)
        generic = words[0] in {"включи", "поставь"} and len(words) > 1

        if not (has_music or has_video or has_radio or has_action or generic):
            return None

        if has_music or has_radio:
            if any(
                word in words
                for word in {"выключи", "останови", "стоп", "хватит"}
            ):
                return CommandResult(True, self.music.stop())

        if has_action:
            if any(word in words for word in {"пауза", "паузу", "приостанови"}):
                return CommandResult(True, self.music.pause())
            if any(
                word in words
                for word in {"продолжи", "продолжай", "возобнови", "играй"}
            ):
                return CommandResult(True, self.music.resume())
            if any(
                word in words for word in {"следующий", "следующую", "дальше"}
            ):
                return CommandResult(True, self.music.next())

        if has_video:
            query = self._music_query(words)
            if not query:
                return CommandResult(True, "Что включить?")
            return self._play_video(query)

        if has_radio:
            return CommandResult(True, self.music.play_radio())

        if has_music:
            query = self._music_query(words)
            if query:
                return self._play_song(query)
            return CommandResult(True, self.music.play_music())

        # Общая форма «включи X»: известные сайты и программы не перехватываем.
        if generic:
            target = [
                word
                for word in words[1:]
                if word not in {"сайт", "страницу", "программу", "приложение"}
            ]
            if target and (
                target[0] in SITES
                or target[0] in PROGRAMS
                or self._as_url(" ".join(target))
            ):
                return None
            if any(word.startswith(_MUSIC_RESERVED) for word in target):
                return None
            query = self._music_query(words)
            if query:
                return self._play_song(query)
        return None

    def _play_video(self, query: str) -> CommandResult:
        url = self.music.resolve_video(query)
        if url:
            self.url_opener(with_autoplay(url))
            return CommandResult(True, f"Включаю видео: {query}.")
        self.url_opener(youtube_search_url(query))
        return CommandResult(
            True, f"Не нашла точное видео, открываю поиск: {query}."
        )

    def _play_song(self, query: str) -> CommandResult:
        stream = self.music.resolve_song(query)
        if stream and self.music.play_stream(stream):
            return CommandResult(True, f"Включаю песню: {query}.")
        self.url_opener(soundcloud_search_url(query))
        return CommandResult(
            True, f"Не нашла трек, открываю поиск: {query}."
        )

    @staticmethod
    def _music_query(words: list[str]) -> str:
        drop = {
            "включи",
            "поставь",
            "мне",
            "пожалуйста",
            "музыку",
            "музыка",
            "песню",
            "песня",
            "трек",
            "видео",
            "клип",
            "видос",
            "радио",
            "ютуб",
            "ютубе",
            "youtube",
            "саундклауд",
            "саундклауде",
            "soundcloud",
        }
        query = " ".join(word for word in words if word not in drop).strip()
        return "" if query in {"на", "в"} else query

    def _build_capabilities(self) -> str:
        return (
            "Я умею: telling время и дату; включать музыку, радио, видео и песни; "
            "ставить таймеры, будильники и напоминания; менять громкость; "
            "отвечать на вопросы по Википедии и через ИИ; открывать сайты и программы; "
            "вести протокол разговора и запоминать факты. "
            "Скажите «пятница, что умеешь» в любой момент."
        ).replace("telling", "говорить")

    def _handle_identity(
        self, clean: str, words: list[str]
    ) -> CommandResult | None:
        if any(word in words for word in {"умеешь", "умеет", "возможност"}) or clean in {
            "что ты можешь",
            "что ты умеешь делать",
        }:
            return CommandResult(True, self.capabilities)
        if clean in {"кто ты", "кто ты такая", "как тебя зовут"}:
            return CommandResult(
                True,
                "Я Friday, ваш голосовой помощник на Raspberry Pi. Зовите меня Пятница.",
            )
        if clean in {"привет", "здравствуй", "здравствуйте", "добрый день"}:
            return CommandResult(True, "Привет! Я Пятница. Чем помочь?")
        if clean in {"пока", "до свидания", "до встречи", "спасибо", "благодарю"}:
            return CommandResult(True, "Пока! Я на связи.")
        return None

    def _handle_system(self, clean: str, words: list[str]) -> CommandResult | None:
        if (
            any(word in words for word in {"статус", "состояние"})
            or "как ты" in clean
            or "как дела" in clean
        ):
            return CommandResult(True, self.reporter.report())
        if any(
            word.startswith(("температур", "жарко", "горяч")) for word in words
        ):
            temp = self.reporter.cpu_temperature()
            if temp is None:
                return CommandResult(True, "Не знаю температуру.")
            return CommandResult(True, f"Температура: {temp:.0f} градусов.")
        if any(word in words for word in {"память", "памяти", "оператив"}) and any(
            word.startswith(("сколько", "статус")) for word in words
        ):
            memory = self.reporter.memory_mb()
            return CommandResult(
                True,
                f"Занято {memory} мегабайт."
                if memory is not None
                else "Не знаю, сколько памяти занято.",
            )
        if any(
            word in words for word in {"сеть", "айпи", "адрес", "интернет"}
        ):
            ip = self.reporter.ip_address()
            return CommandResult(
                True,
                f"Сетевой адрес: {ip}." if ip else "Сеть недоступна.",
            )
        if any(
            word.startswith(("перезагруз", "перезапуст", "выключись", "выключить"))
            for word in words
        ):
            reboot = any(word.startswith("перезаг") for word in words)
            if "точно" not in words and "подтверждаю" not in words:
                action = "перезагрузить" if reboot else "выключить"
                return CommandResult(
                    True,
                    f"Скажите «точно», чтобы {action} Raspberry Pi.",
                )
            ok = self.controller.reboot() if reboot else self.controller.shutdown()
            return CommandResult(
                True,
                "Перезагружаюсь." if ok and reboot else
                "Выключаюсь." if ok else "Не смогла выполнить команду.",
            )
        return None

    def _handle_facts(
        self, raw: str, words: list[str]
    ) -> CommandResult | None:
        if self.facts is None:
            return None
        if words[0] in {"запомни", "запомнить"}:
            parts = raw.split(maxsplit=1)
            fact = parts[1].strip(" ,.!") if len(parts) > 1 else ""
            if fact.startswith("что "):
                fact = fact[4:].strip()
            if not fact:
                return CommandResult(True, "Что запомнить?")
            self.facts.add(fact)
            return CommandResult(True, "Запомнила.")
        if "помнишь" in words or ("знаешь" in words and "мне" in words):
            facts = self.facts.all()
            if not facts:
                return CommandResult(True, "Пока ничего не помню.")
            return CommandResult(True, "Помню: " + "; ".join(facts) + ".")
        if "забудь" in words and "факты" in words:
            self.facts.clear()
            return CommandResult(True, "Забыла все факты.")
        return None

    def _handle_knowledge(self, clean: str) -> CommandResult | None:
        if self.knowledge is None:
            return None
        query = ""
        for prefix in _KNOWLEDGE_PREFIXES:
            if clean.startswith(prefix):
                query = clean[len(prefix):].strip()
                break
        if not query:
            return None
        if any(word in _CONTEXT_WORDS for word in query.split()):
            return None
        answer = self.knowledge(query)
        if not answer:
            return None
        return CommandResult(True, answer)

    def _handle_volume(self, words: list[str]) -> CommandResult | None:
        if "громче" in words:
            level = self.volume.change(10)
            return CommandResult(
                True,
                f"Громкость: {level}%."
                if level is not None
                else "Не смог изменить громкость.",
            )
        if "тише" in words:
            level = self.volume.change(-10)
            return CommandResult(
                True,
                f"Громкость: {level}%."
                if level is not None
                else "Не смог изменить громкость.",
            )
        if "громкость" in words or "volume" in words:
            rest = [
                word
                for word in words
                if word
                not in {
                    "громкость",
                    "volume",
                    "какая",
                    "какой",
                    "сейчас",
                    "на",
                }
            ]
            value = parse_number(rest) if rest else None
            if value is None:
                current = self.volume.get()
                return CommandResult(
                    True,
                    f"Громкость: {current}%."
                    if current is not None
                    else "Не знаю текущую громкость.",
                )
            value = max(0, min(100, value))
            return CommandResult(
                True,
                f"Громкость: {value}%."
                if self.volume.set(value)
                else "Не смог изменить громкость.",
            )
        if "звук" in words:
            if any(
                word in words
                for word in {"выключи", "отключи", "убери", "mute"}
            ):
                return CommandResult(
                    True,
                    "Звук выключен."
                    if self.volume.mute(True)
                    else "Не смог выключить звук.",
                )
            if any(word in words for word in {"включи", "верни", "unmute"}):
                return CommandResult(
                    True,
                    "Звук включён."
                    if self.volume.mute(False)
                    else "Не смог включить звук.",
                )
        return None

    def _handle_timers(
        self, clean: str, words: list[str]
    ) -> CommandResult | None:
        is_reminder = words[0] in {"напомни", "напомнить"}
        if not any(
            word.startswith(("таймер", "будильник")) for word in words
        ) and not is_reminder:
            return None
        if self.timers is None:
            return CommandResult(True, "Таймеры сейчас недоступны.")
        if is_reminder:
            parts = clean.split(maxsplit=1)
            rest = parts[1] if len(parts) > 1 else ""
            seconds = parse_duration(rest)
            if seconds is None:
                return CommandResult(
                    True, "Скажите: «напомни через 10 минут купить хлеб»."
                )
            text = rest
            for word in (
                "через",
                "десять",
                "пять",
                "пятнадцать",
                "минут",
                "минуты",
                "минуту",
                "час",
                "часа",
                "часов",
            ):
                text = text.replace(word, " ")
            text = " ".join(text.split()).strip(" ,.!") or "напоминание"
            self.timers.add_reminder(seconds, text)
            return CommandResult(
                True,
                f"Напомню через {format_duration(seconds)}: {text}.",
            )
        is_alarm = any(word.startswith("будильник") for word in words)
        kind = "alarm" if is_alarm else "timer"
        name = "будильник" if is_alarm else "таймер"

        if self.conversation is not None:
            self.conversation.note_action("последнюю команду")

        if any(
            word in words for word in {"отмени", "отменить", "убери", "удали", "выключи"}
        ):
            count = self.timers.cancel_all(kind)
            if count:
                return CommandResult(True, f"Отменила {name}: {count}.")
            return CommandResult(True, f"Нет активных: {name}.")

        if (
            any(word in words for word in {"какие", "список", "покажи"})
            or len(words) == 1
        ):
            return self._list_timers(kind)

        if is_alarm:
            due = parse_alarm_time(clean, self.now())
            if due is None:
                return CommandResult(
                    True, "Не поняла время. Скажите: «будильник на 7:30»."
                )
            repeat = "каждый" in words and "день" in words
            item = self.timers.add_alarm(due, repeat_daily=repeat)
            suffix = " каждый день" if repeat else ""
            return CommandResult(
                True, f"Будильник на {item.due:%H:%M}{suffix}."
            )

        seconds = parse_duration(clean)
        if seconds is None:
            return self._list_timers(kind)
        self.timers.add_timer(seconds)
        return CommandResult(
            True, f"Таймер поставлен: {format_duration(seconds)}."
        )

    def _list_timers(self, kind: str) -> CommandResult:
        items = self.timers.list(kind) if self.timers else []
        if not items:
            return CommandResult(
                True,
                "Нет активных таймеров."
                if kind == "timer"
                else "Нет активных будильников.",
            )
        parts = []
        for item in items:
            if item.kind == "alarm":
                suffix = " каждый день" if item.repeat_daily else ""
                parts.append(f"{item.id}: {item.due:%H:%M}{suffix}")
            else:
                left = max(
                    0, int((item.due - self.now()).total_seconds())
                )
                parts.append(f"{item.id}: через {format_duration(left)}")
        title = "Таймеры" if kind == "timer" else "Будильники"
        return CommandResult(True, f"{title}: " + "; ".join(parts) + ".")

    @staticmethod
    def weather_url(city: str) -> str:
        query = urllib.parse.urlencode(
            {"format": WEATHER_TEMPLATE, "lang": "ru"}
        )
        return f"https://wttr.in/{urllib.parse.quote(city, safe='')}?{query}"

    def _weather(self, city: str) -> str:
        try:
            raw = self.http_get(self.weather_url(city))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            logger.warning("Погода недоступна: %s", exc)
            return "Не удалось узнать погоду."
        report = " ".join(raw.split())
        if not report:
            return "Сервис погоды ничего не ответил."
        return f"Погода: {report}"
