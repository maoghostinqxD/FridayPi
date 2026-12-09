"""Таймеры и будильники."""

from datetime import datetime, timedelta

from timers import TimerManager, format_duration, parse_alarm_time

NOW = datetime(2026, 12, 8, 22, 0, 0)


def test_format_duration() -> None:
    assert format_duration(600) == "10 минут"
    assert format_duration(3661) == "1 час 1 минута 1 секунда"
    assert format_duration(0) == "0 секунд"


def test_alarm_time_digits() -> None:
    assert parse_alarm_time("будильник на 7:30", NOW) == datetime(
        2026, 12, 9, 7, 30
    )


def test_alarm_time_words() -> None:
    assert parse_alarm_time("на семь тридцать вечера", NOW) == datetime(
        2026, 12, 9, 19, 30
    )


def test_alarm_time_today() -> None:
    now = datetime(2026, 12, 8, 6, 0)
    assert parse_alarm_time("на 7 30", now) == datetime(2026, 12, 8, 7, 30)


def test_alarm_time_invalid() -> None:
    assert parse_alarm_time("будильник", NOW) is None


def test_timer_fires_once() -> None:
    now = [NOW]
    fired = []
    manager = TimerManager(clock=lambda: now[0], on_fire=fired.append)
    item = manager.add_timer(60)

    assert manager.check() == []
    now[0] += timedelta(seconds=61)
    assert [timer.id for timer in manager.check()] == [item.id]
    assert fired and manager.list("timer") == []
    assert manager.check() == []


def test_daily_alarm_repeats() -> None:
    now = [NOW]
    fired = []
    manager = TimerManager(clock=lambda: now[0], on_fire=fired.append)
    alarm = manager.add_alarm(NOW + timedelta(minutes=1), repeat_daily=True)

    now[0] += timedelta(minutes=2)
    assert [timer.id for timer in manager.check()] == [alarm.id]
    remaining = manager.list("alarm")
    assert len(remaining) == 1 and remaining[0].due > now[0]
    assert fired


def test_cancel_all_by_kind() -> None:
    manager = TimerManager(clock=lambda: NOW)
    manager.add_timer(10)
    manager.add_timer(20)
    manager.add_alarm(NOW)
    assert manager.cancel_all("timer") == 2
    assert len(manager.list()) == 1


def test_timers_persist(tmp_path) -> None:
    path = tmp_path / "timers.json"
    manager = TimerManager(clock=lambda: NOW, storage=path)
    item = manager.add_timer(60, "тест")
    assert path.is_file()

    restored = TimerManager(clock=lambda: NOW, storage=path)
    items = restored.list()
    assert len(items) == 1
    assert items[0].id == item.id
    assert items[0].label == "тест"

    restored.cancel_all()
    assert TimerManager(storage=path).list() == []


def test_reminder_kind(tmp_path) -> None:
    manager = TimerManager(clock=lambda: NOW, storage=tmp_path / "timers.json")
    item = manager.add_reminder(600, "купить хлеб")
    assert item.kind == "reminder"
    assert manager.list("reminder")[0].label == "купить хлеб"
