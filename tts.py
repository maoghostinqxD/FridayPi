"""Озвучка: Windows SAPI, RHVoice через Speech Dispatcher или espeak-ng.

На ПК используется системный женский русский голос Windows (SAPI).
На Raspberry Pi — RHVoice через Speech Dispatcher, если он установлен;
иначе espeak-ng. Всё через subprocess, поэтому речь можно прервать.
"""

from __future__ import annotations

import base64
import logging
import os
import shutil
import subprocess
import sys
import threading

from config import Config

logger = logging.getLogger(__name__)


class TTS:
    """Единый интерфейс, разные backend'ы под Windows и Linux/Pi."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._process: subprocess.Popen[bytes] | None = None
        self._backend: str | None = None
        self._lock = threading.Lock()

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
            return self._process is not None and self._process.poll() is None

    def speak(self, text: str) -> bool:
        """Произносит текст. False, если движка нет или речь прервали."""
        text = (text or "").strip()
        if not text:
            return False
        backend = self.backend()
        if backend == "sapi":
            prepared = self._sapi_command(text)
            if prepared is None:
                logger.warning("PowerShell не найден, текст не озвучен: %s", text)
                return False
            command, env = prepared
            return self._run(command, None, env, backend)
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
            backend = self._backend
        if process is not None:
            try:
                process.terminate()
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

    # --- backend'ы ---

    def _sapi_command(
        self, text: str
    ) -> tuple[list[str], dict[str, str]] | None:
        """Windows SAPI через PowerShell: без сторонних пакетов."""
        powershell = shutil.which("powershell") or shutil.which("pwsh")
        if not powershell:
            return None
        voice = self.config.sapi_voice.replace("'", "''")
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$names = @($s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }); "
            f"if ($names -contains '{voice}') {{ $s.SelectVoice('{voice}') }}; "
            "$t = [Text.Encoding]::UTF8.GetString("
            "[Convert]::FromBase64String($env:FRIDAY_TTS_TEXT)); "
            "$s.Speak($t)"
        )
        env = os.environ.copy()
        env["FRIDAY_TTS_TEXT"] = base64.b64encode(text.encode("utf-8")).decode("ascii")
        return [powershell, "-NoProfile", "-NonInteractive", "-Command", script], env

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
