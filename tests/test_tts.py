"""TTS: выбор backend, команды, отсутствие движка, остановка."""

import base64

from tts import TTS


def test_backend_windows(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "win32")
    monkeypatch.setattr(
        "tts.shutil.which",
        lambda name: "powershell.exe" if name == "powershell" else None,
    )
    assert TTS(config).backend() == "sapi"


def test_backend_linux_speechd(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "linux")
    monkeypatch.setattr(
        "tts.shutil.which",
        lambda name: "/usr/bin/spd-say" if name == "spd-say" else None,
    )
    assert TTS(config).backend() == "speechd"


def test_backend_linux_espeak(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "linux")
    monkeypatch.setattr(
        "tts.shutil.which",
        lambda name: "/usr/bin/espeak-ng" if name == "espeak-ng" else None,
    )
    assert TTS(config).backend() == "espeak"


def test_no_backend(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "linux")
    monkeypatch.setattr("tts.shutil.which", lambda name: None)
    tts = TTS(config)
    assert tts.backend() == "none"
    assert tts.available is False
    assert tts.speak("привет") is False


def test_sapi_command(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.shutil.which", lambda name: "powershell.exe")
    command, env = TTS(config)._sapi_command("привет")
    assert command[0] == "powershell.exe"
    assert "-NoProfile" in command
    assert "Microsoft Irina Desktop" in command[-1]
    assert base64.b64decode(env["FRIDAY_TTS_TEXT"]).decode("utf-8") == "привет"


def test_speechd_command(monkeypatch, config) -> None:
    monkeypatch.setattr(
        "tts.shutil.which",
        lambda name: "/usr/bin/spd-say" if name == "spd-say" else None,
    )
    command = TTS(config)._speechd_command("привет")
    assert command[:2] == ["/usr/bin/spd-say", "-w"]
    assert command[-1] == "привет"


def test_espeak_command(monkeypatch, config) -> None:
    monkeypatch.setattr(
        "tts.shutil.which",
        lambda name: "/usr/bin/espeak-ng" if name == "espeak-ng" else None,
    )
    command = TTS(config)._espeak_command()
    assert command[0] == "/usr/bin/espeak-ng"
    assert "ru+f3" in command


def test_speak_espeak_passes_text_via_stdin(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "linux")
    monkeypatch.setattr(
        "tts.shutil.which",
        lambda name: "/usr/bin/espeak-ng" if name == "espeak-ng" else None,
    )
    calls = {}

    class FakeProcess:
        returncode = 0

        def communicate(self, data=None):
            calls["data"] = data
            return b"", b""

        def terminate(self):
            calls["terminated"] = True

        def poll(self):
            return 0

    def fake_popen(command, **kwargs):
        calls["command"] = command
        return FakeProcess()

    monkeypatch.setattr("tts.subprocess.Popen", fake_popen)

    assert TTS(config).speak("привет") is True
    assert calls["command"][0] == "/usr/bin/espeak-ng"
    assert calls["data"] == "привет".encode("utf-8")


def test_stop_terminates(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "win32")
    tts = TTS(config)
    calls = {}

    class FakeProcess:
        def terminate(self):
            calls["terminated"] = True

    tts._process = FakeProcess()
    tts.stop()
    assert calls.get("terminated")
