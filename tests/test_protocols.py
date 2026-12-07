"""Протокол разговора: включение, запись, выключение."""

from datetime import datetime

from protocols import ProtocolRecorder

NOW = datetime(2026, 12, 7, 14, 5, 0)


def test_toggle_and_record(tmp_path) -> None:
    recorder = ProtocolRecorder(tmp_path / "protocols", clock=lambda: NOW)

    active, path = recorder.toggle()
    assert active and path is not None and path.is_file()

    recorder.record("user", "привет")
    recorder.record("assistant", "здравствуйте")
    text = path.read_text(encoding="utf-8")
    assert "Вы:" in text and "Friday:" in text
    assert "привет" in text and "здравствуйте" in text

    active, same_path = recorder.toggle()
    assert not active and same_path == path

    size = path.stat().st_size
    recorder.record("user", "после выключения")
    assert path.stat().st_size == size
