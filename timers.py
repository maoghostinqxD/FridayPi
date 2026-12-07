"""Таймеры и будильники для колонки."""

from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Callable

from numerals import parse_number_sequence, plural, tokenize


@dataclass
class TimerItem:
    id: int
    kind: str  # "timer" | "alarm"
    due: datetime
    label: str
    repeat_daily: bool = False


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if hours:
        parts.append(f"{hours} {plural(hours, 'час', 'часа', 'часов')}")
    if minutes:
        parts.append(f"{minutes} {plural(minutes, 'минута', 'минуты', 'минут')}")
    if secs or not parts:
        parts.append(f"{secs} {plural(secs, 'секунда', 'секунды', 'секунд')}")
    return " ".join(parts)


def parse_alarm_time(text: str, now: datetime) -> datetime | None:
    """«будильник на 7:30», «на семь тридцать вечера» → ближайшее будущее."""
    tokens = tokenize(text)
    numbers = parse_number_sequence(tokens)
    if not numbers:
        return None
    hour = numbers[0]
    minute = numbers[1] if len(numbers) > 1 else 0
    if "вечера" in tokens or "дня" in tokens:
        if hour < 12:
            hour += 12
    elif "утра" in tokens or "ночи" in tokens:
        if hour == 12:
            hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if due <= now:
        due += timedelta(days=1)
    return due


class TimerManager:
    """Хранит таймеры, проверяет их в фоне и отдаёт события наружу."""

    def __init__(
        self,
        clock: Callable[[], datetime] = datetime.now,
        on_fire: Callable[[TimerItem], None] | None = None,
    ) -> None:
        self.clock = clock
        self.on_fire = on_fire
        self._items: dict[int, TimerItem] = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, interval: float = 0.5) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, args=(interval,), daemon=True, name="friday-timers"
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def _loop(self, interval: float) -> None:
        while not self._stop.wait(interval):
            self.check()

    def add_timer(self, seconds: int, label: str = "") -> TimerItem:
        if seconds <= 0:
            raise ValueError("Длительность таймера должна быть больше нуля")
        due = self.clock() + timedelta(seconds=seconds)
        return self._add("timer", due, label or format_duration(seconds))

    def add_alarm(
        self, due: datetime, label: str = "", repeat_daily: bool = False
    ) -> TimerItem:
        return self._add("alarm", due, label or f"{due:%H:%M}", repeat_daily)

    def _add(
        self,
        kind: str,
        due: datetime,
        label: str,
        repeat_daily: bool = False,
    ) -> TimerItem:
        with self._lock:
            item = TimerItem(next(self._ids), kind, due, label, repeat_daily)
            self._items[item.id] = item
            return replace(item)

    def list(self, kind: str | None = None) -> list[TimerItem]:
        with self._lock:
            items = [
                replace(item)
                for item in self._items.values()
                if kind is None or item.kind == kind
            ]
        return sorted(items, key=lambda item: item.due)

    def cancel(self, timer_id: int) -> bool:
        with self._lock:
            return self._items.pop(timer_id, None) is not None

    def cancel_all(self, kind: str | None = None) -> int:
        with self._lock:
            ids = [
                item.id
                for item in self._items.values()
                if kind is None or item.kind == kind
            ]
            for timer_id in ids:
                del self._items[timer_id]
            return len(ids)

    def check(self) -> list[TimerItem]:
        """Срабатывает всё, что уже наступило. Возвращает сработавшие."""
        now = self.clock()
        fired: list[TimerItem] = []
        with self._lock:
            for item in list(self._items.values()):
                if item.due > now:
                    continue
                fired.append(replace(item))
                if item.repeat_daily:
                    while item.due <= now:
                        item.due += timedelta(days=1)
                else:
                    del self._items[item.id]
        for item in fired:
            if self.on_fire is not None:
                self.on_fire(item)
        return fired
