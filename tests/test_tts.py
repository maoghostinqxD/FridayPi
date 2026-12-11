"""TTS: выбор backend, команды, постоянный SAPI-процесс, остановка."""

import base64

import dataclasses

from tts import TTS


def test_backend_rhvoice(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "linux")
    monkeypatch.setattr("tts.shutil.which", lambda name: "/usr/bin/RHVoice-client" if name == "RHVoice-client" else None)
    assert TTS(config).backend() == "rhvoice"


def test_backend_remote(monkeypatch, config) -> None:
    config = dataclasses.replace(config, tts_url="http://192.168.0.102:11435")
    assert TTS(config).backend() == "remote"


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


def test_ssml_is_valid_document() -> None:
    text = TTS._ssml("Привет. Я Пятница, как дела?")
    assert text.startswith('<speak version="1.0"')
    assert text.endswith("</speak>")
    assert '<break time="260ms"/>' in text
    assert '<break time="130ms"/>' in text
    assert "<emphasis>Пятница</emphasis>" in text
    # Кавычки атрибутов не должны конфликтовать с текстом внутри тегов.
    assert text.count('"') % 2 == 0


def test_ssml_escapes_markup() -> None:
    text = TTS._ssml("2 < 3 & 4")
    assert "&lt;" in text and "&amp;" in text


def test_sapi_speaker_is_reused(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "win32")
    monkeypatch.setattr("tts.shutil.which", lambda name: "powershell.exe")
    calls = {"started": 0, "written": []}

    class FakeSpeaker:
        def __init__(self):
            self.stdin = self
            self.stdout = self

        def poll(self):
            return None

        def write(self, data):
            calls["written"].append(data)

        def flush(self):
            pass

        def readline(self):
            return b"DONE\n"

        def terminate(self):
            calls["terminated"] = True

    def fake_start():
        calls["started"] += 1
        return FakeSpeaker()

    tts = TTS(config)
    monkeypatch.setattr(tts, "_start_speaker", fake_start)

    assert tts.speak("раз") is True
    assert tts.speak("два") is True
    assert calls["started"] == 1
    assert len(calls["written"]) == 2
    decoded = base64.b64decode(calls["written"][0].strip()).decode("utf-8")
    assert decoded.startswith("<speak ")
    assert decoded.endswith("</speak>")
    assert "раз" in decoded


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


def test_stop_terminates_process(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "win32")
    tts = TTS(config)
    calls = {}

    class FakeProcess:
        def terminate(self):
            calls["terminated"] = True

    tts._process = FakeProcess()
    tts.stop()
    assert calls.get("terminated")


def test_stop_terminates_speaker(monkeypatch, config) -> None:
    monkeypatch.setattr("tts.sys.platform", "win32")
    tts = TTS(config)
    calls = {}

    class FakeSpeaker:
        def terminate(self):
            calls["terminated"] = True

    tts._speaker = FakeSpeaker()
    tts.stop()
    assert calls.get("terminated")
