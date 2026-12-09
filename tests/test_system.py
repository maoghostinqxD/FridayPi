"""Статус Pi и перезагрузка с подтверждением."""

from system import SystemController, SystemReporter


class Result:
    def __init__(self, stdout: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.returncode = returncode


def test_reporter(monkeypatch) -> None:
    reporter = SystemReporter(runner=lambda *a, **k: Result("192.168.0.10\n"))
    monkeypatch.setattr("system.Path.read_text", lambda self, **k: "45000")
    import system

    monkeypatch.setattr(system.platform, "system", lambda: "Linux")
    monkeypatch.setattr(system.platform, "machine", lambda: "aarch64")
    report = reporter.report()
    assert "aarch64" in report
    assert "45 градусов" in report
    assert "192.168.0.10" in report


def test_controller_dry_run() -> None:
    controller = SystemController(dry_run=True)
    assert controller.reboot() is True
    assert controller.shutdown() is True


def test_controller_without_root(monkeypatch) -> None:
    import system

    monkeypatch.setattr(system.sys, "platform", "linux")
    controller = SystemController(dry_run=False)
    monkeypatch.setattr("system._is_root", lambda: False)
    assert controller.reboot() is False


def test_controller_with_root(monkeypatch) -> None:
    import system

    monkeypatch.setattr(system.sys, "platform", "linux")
    calls = []
    controller = SystemController(
        runner=lambda command, **kwargs: calls.append(command) or Result(),
        dry_run=False,
    )
    monkeypatch.setattr("system._is_root", lambda: True)
    assert controller.reboot() is True
    assert calls == [["reboot"]]