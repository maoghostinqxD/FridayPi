"""Локальные команды Friday. Только то, что реально нужно без экрана.

Порядок в handle(): самые частые проверки первыми, без сетевых вызовов
в быстром пути. Всё, что не распознано, получает честный ответ «не знаю».
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from audio import normalize
from config import Config
from facts_base import find_topic
from memory import FactStore, Memory
from numerals import parse_duration, plural
from protocols import ProtocolRecorder
from system import SystemController, SystemReporter
from timers import TimerManager, format_duration, parse_alarm_time
from volume import VolumeController

logger = logging.getLogger(__name__)

MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)
WEEKDAYS = (
    "понедельник", "вторник", "среда", "четверг",
    "пятница", "суббота", "воскресенье",
)

TIME_WORDS = (
    "время", "сколько времени", "сколько время", "который час",
    "что время", "скажи время",
)
DATE_WORDS = ("дата", "какое сегодня число", "какой сегодня день", "число")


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
        f"{MONTHS[moment.month - 1]} {moment.year} года."
    )


@dataclass
class CommandResult:
    handled: bool = False
    spoken: str | None = None


class CommandRouter:
    """Тонкий роутер: только локальные команды, без сайтов и GUI."""

    def __init__(
        self,
        config: Config,
        memory: Memory,
        protocols: ProtocolRecorder,
        now: Callable[[], datetime] = datetime.now,
        http_get: Callable[[str], str] | None = None,
        volume: VolumeController | None = None,
        timers: TimerManager | None = None,
        facts: FactStore | None = None,
        reporter: SystemReporter | None = None,
        controller: SystemController | None = None,
    ) -> None:
        self.config = config
        self.memory = memory
        self.protocols = protocols
        self.now = now
        self.http_get = http_get or self._default_http_get
        self.volume = volume or VolumeController(config)
        self.timers = timers
        self.facts = facts
        self.reporter = reporter or SystemReporter()
        self.controller = controller or SystemController()
        self._region: str | None = None
        self._capabilities = (
            "Я умею: говорить время и дату, показывать погоду вашего региона, "
            "ставить таймеры и будильники, менять громкость, вести протокол, "
            "запоминать факты и отвечать на вопросы."
        )

    @staticmethod
    def _default_http_get(url: str) -> str:
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.read().decode("utf-8", errors="replace")

    @staticmethod
    def _starts_with(text: str, phrases) -> bool:
        return any(text == phrase or text.startswith(phrase + " ") for phrase in phrases)

    def handle(self, text: str) -> CommandResult:
        clean = normalize(text)
        if not clean:
            return CommandResult()
        words = clean.split()
        first = words[0]

        # 1. Быстрые локальные команды — без сети и без ИИ.
        if first in {"стоп", "остановись"}:
            return CommandResult(True)
        if self._starts_with(clean, TIME_WORDS):
            return CommandResult(True, format_time(self.now()))
        if self._starts_with(clean, DATE_WORDS):
            return CommandResult(True, format_date(self.now()))
        if self._starts_with(clean, ("что умеешь", "что можешь")):
            return CommandResult(True, self._capabilities)
        if clean in {"кто ты", "кто ты такая", "как тебя зовут"}:
            return CommandResult(True, "Я Friday, ваш голосовой помощник.")
        if clean in {"привет", "здравствуйте", "добрый день"}:
            return CommandResult(True, "Привет! Чем помочь?")
        if clean in {"спасибо", "пока", "до свидания"}:
            return CommandResult(True, "Пока! Я на связи.")

        if first in {"погода", "weather"}:
            city = " ".join(words[1:]) or self._region_name()
            return CommandResult(True, self._weather(city))

        volume = self._volume(words)
        if volume is not None:
            return CommandResult(True, volume)

        timers = self._timers(clean, words)
        if timers is not None:
            return CommandResult(True, timers)

        if first in {"протокол", "protocol"}:
            active, path = self.protocols.toggle()
            return CommandResult(
                True, f"Протокол {'включён' if active else 'выключен'}."
            )

        memory = self._memory(clean, words)
        if memory is not None:
            return CommandResult(True, memory)

        if first in {"статус", "температура"}:
            return CommandResult(True, self.reporter.report())

        if first in {"спроси", "вопрос"}:
            return CommandResult(True, "Я не знаю ответа на этот вопрос.")

        # Всё остальное — честно «не знаю», без ИИ.
        return CommandResult(True, "Я не знаю ответа на этот вопрос.")

    # ---REGION / WEATHER-------------------------------------------------

    def _region_name(self) -> str:
        if self._region:
            return self._region
        try:
            with urllib.request.urlopen(
                "https://ipwho.is/?lang=ru", timeout=3
            ) as response:
                data = json.loads(response.read().decode("utf-8"))
            self._region = str(data.get("city") or "").strip() or "Москва"
        except Exception:  # noqa: BLE001
            self._region = "Москва"
        return self._region

    @staticmethod
    def _say_temp(raw: str) -> str:
        match = re.search(r"-?\d+", raw)
        if not match:
            return raw.strip()
        number = int(match.group(0))
        return f"{'минус' if number < 0 else 'плюс'} {abs(number)} градусов"

    def _weather(self, city: str) -> str:
        fmt = urllib.parse.quote("%t %C")
        url = f"https://wttr.in/{urllib.parse.quote(city, safe='')}?format={fmt}&lang=ru"
        try:
            raw = self.http_get(url)
        except (urllib.error.URLError, OSError, ValueError):
            return "Не удалось узнать погоду."
        raw = raw.replace("°C", "").replace("°", "")
        raw = re.sub(r"[^\w\s\-+,.:]", " ", raw, flags=re.UNICODE)
        parts = raw.split(maxsplit=1)
        if not parts:
            return "Не удалось узнать погоду."
        temp = self._say_temp(parts[0])
        condition = parts[1].strip(" ,.;:") if len(parts) > 1 else ""
        return f"В {city} {temp}, {condition}." if condition else f"В {city} {temp}."

    # ---VOLUME-----------------------------------------------------------

    def _volume(self, words: list[str]) -> str | None:
        if "громче" in words:
            level = self.volume.change(10)
            return f"Громкость: {level}%." if level is not None else "Не смог изменить громкость."
        if "тише" in words:
            level = self.volume.change(-10)
            return f"Громкость: {level}%." if level is not None else "Не смог изменить громкость."
        if "громкость" in words or "volume" in words:
            rest = [w for w in words if w not in {"громкость", "volume", "какая", "какой", "сейчас", "на"}]
            digits = [int(w) for w in rest if w.isdigit()]
            if not digits:
                current = self.volume.get()
                return f"Громкость: {current}%." if current is not None else "Не знаю громкость."
            value = max(0, min(100, digits[0]))
            return f"Громкость: {value}%." if self.volume.set(value) else "Не смог изменить громкость."
        if "звук" in words:
            if any(w in words for w in {"выключи", "отключи", "убери"}):
                return "Звук выключен." if self.volume.mute(True) else "Не смог выключить звук."
            if any(w in words for w in {"включи", "верни"}):
                return "Звук включён." if self.volume.mute(False) else "Не смог включить звук."
        return None

    # ---TIMERS-----------------------------------------------------------

    def _timers(self, clean: str, words: list[str]) -> str | None:
        if self.timers is None:
            return None
        if words[0] in {"напомни", "напомнить"}:
            seconds = parse_duration(" ".join(words[1:]))
            if seconds is None:
                return "Скажите: напомни через 10 минут купить хлеб."
            text = " ".join(
                w for w in words[1:] if not w.isdigit() and w not in {"через", "минут", "минуты", "минуту", "час", "часа", "часов"}
            ).strip(" ,.!") or "напоминание"
            self.timers.add_reminder(seconds, text)
            return f"Напомню через {format_duration(seconds)}: {text}."

        if not any(w.startswith(("таймер", "будильник")) for w in words):
            return None
        kind = "alarm" if any(w.startswith("будильник") for w in words) else "timer"
        label = "будильник" if kind == "alarm" else "таймер"
        if any(w in words for w in {"отмени", "убери", "удали", "выключи"}):
            count = self.timers.cancel_all(kind)
            return f"Отменила {label}: {count}." if count else f"Нет активных: {label}."
        if any(w in words for w in {"какие", "список", "покажи"}) or len(words) == 1:
            items = self.timers.list(kind)
            if not items:
                return f"Нет активных: {label}."
            return "; ".join(f"{i.id}: {i.label}" for i in items)
        if kind == "alarm":
            due = parse_alarm_time(clean, self.now())
            if due is None:
                return "Не поняла время. Скажите: будильник на 7:30."
            repeat = "каждый" in words and "день" in words
            self.timers.add_alarm(due, repeat_daily=repeat)
            return f"Будильник на {due:%H:%M}."
        seconds = parse_duration(clean)
        if seconds is None:
            return "Не поняла длительность."
        self.timers.add_timer(seconds)
        return f"Таймер поставлен: {format_duration(seconds)}."

    # ---MEMORY-----------------------------------------------------------

    def _memory(self, clean: str, words: list[str]) -> str | None:
        if clean in {"забудь контекст", "очисти память", "забудь все"}:
            self.memory.clear()
            return "Контекст забыт."
        if self.facts is None:
            return None
        if words[0] in {"запомни", "запомнить"}:
            fact = clean.split(maxsplit=1)
            fact = fact[1].strip(" ,.!") if len(fact) > 1 else ""
            while fact.startswith(("что ", "что бы ", "чтобы ")):
                fact = fact.split(maxsplit=1)[-1]
            if not fact:
                return "Что запомнить?"
            self.facts.add(fact)
            return "Запомнила."
        if "помнишь" in words or clean in {"что ты помнишь"}:
            facts = self.facts.all()
            return "Помню: " + "; ".join(facts) + "." if facts else "Пока ничего не помню."
        if "забудь" in words and "факты" in words:
            self.facts.clear()
            return "Забыла все факты."
        if clean in {"забудь контекст", "очисти память"}:
            self.memory.clear()
            return "Контекст забыт."
        return None
