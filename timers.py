"""Таймеры и будильники для колонки."""

from __future__ import annotations


import json
import logging
import os
import threading
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from numerals import parse_number_sequence, plural, tokenize

logger = logging.getLogger(__name__)


@dataclass
class TimerItem:
    id: int
    kind: str  # "timer" | "alarm" | "reminder"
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
        storage: Path | None = None,
    ) -> None:
        self.clock = clock
        self.on_fire = on_fire
        self.storage = Path(storage) if storage else None
        self._items: dict[int, TimerItem] = {}
        self._next_id = 1
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.load()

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

    def add_timer(
        self, seconds: int, label: str = "", kind: str = "timer"
    ) -> TimerItem:
        if seconds <= 0:
            raise ValueError("Длительность таймера должна быть больше нуля")
        due = self.clock() + timedelta(seconds=seconds)
        return self._add(kind, due, label or format_duration(seconds))

    def add_alarm(
        self, due: datetime, label: str = "", repeat_daily: bool = False
    ) -> TimerItem:
        return self._add("alarm", due, label or f"{due:%H:%M}", repeat_daily)

    def add_reminder(self, seconds: int, text: str) -> TimerItem:
        return self.add_timer(seconds, text, kind="reminder")

    def _add(
        self,
        kind: str,
        due: datetime,
        label: str,
        repeat_daily: bool = False,
    ) -> TimerItem:
        with self._lock:
            item = TimerItem(self._next_id, kind, due, label, repeat_daily)
            self._next_id += 1
            self._items[item.id] = item
            self.save()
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
            exists = self._items.pop(timer_id, None) is not None
            if exists:
                self.save()
            return exists

    def cancel_all(self, kind: str | None = None) -> int:
        with self._lock:
            ids = [
                item.id
                for item in self._items.values()
                if kind is None or item.kind == kind
            ]
            for timer_id in ids:
                del self._items[timer_id]
            if ids:
                self.save()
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
            if fired:
                self.save()
        for item in fired:
            if self.on_fire is not None:
                self.on_fire(item)
        return fired

    def save(self) -> None:
        if self.storage is None:
            return
        try:
            self.storage.parent.mkdir(parents=True, exist_ok=True)
            payload = [
                {**asdict(item), "due": item.due.isoformat()}
                for item in self._items.values()
            ]
            tmp = self.storage.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp, self.storage)
        except (OSError, TypeError, ValueError) as exc:
            logger.warning("Не удалось сохранить таймеры: %s", exc)

    def load(self) -> None:
        if self.storage is None or not self.storage.is_file():
            return
        try:
            payload = json.loads(self.storage.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("Не удалось прочитать таймеры: %s", exc)
            return
        if not isinstance(payload, list):
            return
        with self._lock:
            for entry in payload:
                if not isinstance(entry, dict):
                    continue
                try:
                    item = TimerItem(
                        id=int(entry["id"]),
                        kind=str(entry["kind"]),
                        due=datetime.fromisoformat(entry["due"]),
                        label=str(entry.get("label", "")),
                        repeat_daily=bool(entry.get("repeat_daily", False)),
                    )
                except (KeyError, TypeError, ValueError):
                    continue
                if item.kind not in {"timer", "alarm", "reminder"}:
                    continue
                self._items[item.id] = item
                self._next_id = max(self._next_id, item.id + 1)
