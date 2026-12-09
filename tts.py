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
        """Лёгкая разметка: паузы после знаков и ударение на имени."""
        escaped = html.escape(text, quote=False)
        escaped = _PAUSE_RE.sub(
            r'\1<break time="260ms"/> ', escaped
        )
        escaped = _COMMA_RE.sub(r',<break time="130ms"/> ', escaped)
        escaped = _STRESS_RE.sub(
            lambda match: f'<emphasis>{match.group(0)}</emphasis>', escaped
        )
        return escaped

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
            "$xml = [System.Security.SecurityElement]::Escape($t); "
            "$ssml = '<speak version=\"1.0\" "
            "xmlns=\"http://www.w3.org/2001/10/Synthesis\" "
            "xml:lang=\"ru-RU\">' + $xml + '</speak>'; "
            "$s.SpeakSsml($ssml); "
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
