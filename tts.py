"""Озвучка: Windows SAPI, RHVoice через Speech Dispatcher или espeak-ng.

На Windows держим один постоянный процесс PowerShell с SAPI: голос загружается
один раз, поэтому между предложениями нет пауз на запуск. На Pi используются
лёгкие RHVoice/espeak-ng. Речь можно прервать командой «стоп».
"""

from __future__ import annotations

import atexit
import base64
import html
import logging
import os
import random
import re
import shutil
import subprocess
import sys
import threading

from config import Config

logger = logging.getLogger(__name__)

_PAUSE_RE = re.compile(r"([.!?…])\s+")
_COMMA_RE = re.compile(r",\s+")
_STRESS_RE = re.compile(r"\b(пятница|Friday|Пятница)\b", re.IGNORECASE)


class TTS:
    """Единый интерфейс, разные backend'ы под Windows и Linux/Pi."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._process: subprocess.Popen[bytes] | None = None
        self._speaker: subprocess.Popen[bytes] | None = None
        self._backend: str | None = None
        self._lock = threading.Lock()
        atexit.register(self.close)

    def backend(self) -> str:
        # Удалённый голос с ПК (Ирина) имеет наивысший приоритет.
        if self.config.tts_url:
            return "remote"
        if shutil.which("RHVoice-client") and sys.platform.startswith("linux"):
            return "rhvoice"
        if sys.platform.startswith("win"):
            if shutil.which("powershell") or shutil.which("pwsh"):
                return "sapi"
            return "none"
        if shutil.which("spd-say"):
            return "speechd"
        if shutil.which("espeak-ng") or shutil.which("espeak"):
            return "espeak"
        return "none"

    @property
    def available(self) -> bool:
        return self.backend() != "none"

    @property
    def speaking(self) -> bool:
        with self._lock:
            if self._speaker is not None and self._speaker.poll() is None:
                return True
            return self._process is not None and self._process.poll() is None

    def speak(self, text: str) -> bool:
        """Произносит текст. False, если движка нет или речь прервали."""
        text = (text or "").strip()
        if not text:
            return False
        backend = self.backend()
        if backend == "rhvoice":
            return self._speak_rhvoice(text)
        if backend == "remote":
            return self._speak_remote(text)
        if backend == "sapi":
            return self._speak_sapi(text)
        if backend == "speechd":
            return self._run(self._speechd_command(text), None, None, backend)
        if backend == "espeak":
            command = self._espeak_command()
            if command is None:
                return False
            return self._run(command, text.encode("utf-8"), None, backend)
        logger.warning("TTS не найден, текст не озвучен: %s", text)
        return False

    def stop(self) -> None:
        """Прерывает текущую речь (используется командой «стоп»)."""
        with self._lock:
            process = self._process
            speaker = self._speaker
            self._speaker = None
            backend = self._backend
        if process is not None:
            try:
                process.terminate()
            except OSError:
                pass
        if speaker is not None:
            try:
                speaker.terminate()
            except OSError:
                pass
        if backend == "speechd" and not sys.platform.startswith("win"):
            binary = shutil.which("spd-say")
            if binary:
                try:
                    subprocess.run(
                        [binary, "-C"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=2,
                        check=False,
                    )
                except (OSError, subprocess.SubprocessError):
                    pass

    def close(self) -> None:
        self.stop()

    def _speak_rhvoice(self, text: str) -> bool:
        """RHVoice: женский голос локально на Pi, WAV в stdout -> aplay."""
        import tempfile

        binary = shutil.which("RHVoice-client")
        if not binary:
            return False
        process = None
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
            path = handle.name
        try:
            with open(path, "wb") as out:
                with self._lock:
                    self._process = subprocess.Popen(
                        [
                            binary,
                            "-s", self.config.rhvoice_voice,
                            "-r", "0.1",
                        ],
                        stdin=subprocess.PIPE,
                        stdout=out,
                        stderr=subprocess.DEVNULL,
                    )
                    process = self._process
                    process.stdin.write(text.encode("utf-8"))
                    process.stdin.close()
                code = process.wait(timeout=60)
            if code != 0:
                return False
            player = shutil.which("aplay") or shutil.which("paplay")
            with self._lock:
                self._process = subprocess.Popen(
                    [player, "-q", path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                process = self._process
            return process.wait(timeout=120) == 0
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("RHVoice: %s", exc)
            return False
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None
            try:
                import os

                os.unlink(path)
            except OSError:
                pass

    def _speak_remote(self, text: str) -> bool:
        """Живой голос с ПК: получаем WAV и играем его через ALSA/aplay."""
        import json
        import tempfile
        import urllib.request

        payload = json.dumps({"text": text}).encode("utf-8")
        request = urllib.request.Request(
            self.config.tts_url + "/speak",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(
                request, timeout=max(30, self.config.ai_timeout)
            ) as response:
                audio = response.read()
        except (OSError, urllib.error.URLError) as exc:
            logger.warning("Удалённый TTS недоступен: %s", exc)
            return False
        if not audio:
            return False
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
            handle.write(audio)
            path = handle.name
        try:
            player = shutil.which("aplay") or shutil.which("paplay")
            if not player:
                return False
            with self._lock:
                self._process = subprocess.Popen(
                    [player, "-q", path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                process = self._process
            code = process.wait(timeout=120)
            return code == 0
        except (OSError, subprocess.SubprocessError):
            return False
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None
            try:
                import os

                os.unlink(path)
            except OSError:
                pass

    # --- Windows SAPI: один процесс на все предложения ---

    def _speak_sapi(self, text: str) -> bool:
        with self._lock:
            speaker = self._speaker
            if speaker is None or speaker.poll() is not None:
                speaker = self._start_speaker()
                self._speaker = speaker
        if speaker is None:
            return False
        try:
            speaker.stdin.write(
                base64.b64encode(self._ssml(text).encode("utf-8")) + b"\n"
            )
            speaker.stdin.flush()
            reply = speaker.stdout.readline()
        except (OSError, ValueError, AttributeError) as exc:
            logger.warning("SAPI: %s", exc)
            reply = b""
        if reply.strip() == b"DONE":
            return True
        with self._lock:
            if self._speaker is speaker:
                self._speaker = None
        try:
            speaker.terminate()
        except OSError:
            pass
        return False

    @staticmethod
    def _ssml(text: str) -> str:
        """Готовый SSML-документ: паузы и ударение, всё экранировано."""
        escaped = html.escape(text, quote=True)
        escaped = _PAUSE_RE.sub(
            r'\1<break time="260ms"/> ', escaped
        )
        escaped = _COMMA_RE.sub(r',<break time="130ms"/> ', escaped)
        escaped = _STRESS_RE.sub(
            lambda match: f"<emphasis>{match.group(0)}</emphasis>", escaped
        )
        return (
            '<speak version="1.0" '
            'xmlns="http://www.w3.org/2001/10/Synthesis" '
            f'xml:lang="ru-RU">{escaped}</speak>'
        )

    def _start_speaker(self) -> subprocess.Popen[bytes] | None:
        command = self._speaker_command()
        if command is None:
            return None
        try:
            return subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
        except OSError as exc:
            logger.warning("Не удалось запустить SAPI: %s", exc)
            return None

    def _speaker_command(self) -> list[str] | None:
        powershell = shutil.which("powershell") or shutil.which("pwsh")
        if not powershell:
            return None
        voice = self.config.sapi_voice.replace("'", "''")
        rate = max(-10, min(10, int(self.config.sapi_rate)))
        volume = max(0, min(100, int(self.config.sapi_volume)))
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$names = @($s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }); "
            f"if ($names -contains '{voice}') {{ $s.SelectVoice('{voice}') }}; "
            f"$s.Rate = {rate}; $s.Volume = {volume}; "
            "while ($true) { "
            "$line = [Console]::In.ReadLine(); "
            "if ($null -eq $line) { break }; "
            "if ($line -eq '') { continue }; "
            "$t = [Text.Encoding]::UTF8.GetString("
            "[Convert]::FromBase64String($line)); "
            "$s.SpeakSsml($t); "
            "[Console]::Out.WriteLine('DONE'); [Console]::Out.Flush() }"
        )
        return [
            powershell,
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            script,
        ]

    # --- Linux/Pi backend'ы ---

    def _speechd_command(self, text: str) -> list[str]:
        binary = shutil.which("spd-say") or "spd-say"
        return [binary, "-w", "-l", self.config.tts_voice, "--", text]

    def _espeak_command(self) -> list[str] | None:
        binary = shutil.which("espeak-ng") or shutil.which("espeak")
        if not binary:
            return None
        voice = self.config.tts_voice
        variant = self.config.tts_variant.strip()
        if variant:
            voice += variant if variant.startswith("+") else "+" + variant
        return [
            binary,
            "-v",
            voice,
            "-s",
            str(self.config.tts_rate),
            "-p",
            str(self.config.tts_pitch),
            "-a",
            str(self.config.tts_amplitude),
            "-g",
            str(self.config.tts_gap),
        ]

    def _run(
        self,
        command: list[str],
        input_bytes: bytes | None = None,
        env: dict[str, str] | None = None,
        backend: str | None = None,
    ) -> bool:
        with self._lock:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE if input_bytes is not None else subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
            )
            process = self._process
            self._backend = backend
        try:
            process.communicate(input_bytes)
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None
        return process.returncode == 0
