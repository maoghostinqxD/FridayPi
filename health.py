"""Проверка конфигурации Friday до запуска.

Возвращает понятные ошибки вместо traceback. Используется и CLI (`--doctor`),
и основным циклом.
"""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from config import Config
from tts import TTS


@dataclass
class CheckResult:
    ok: bool
    name: str
    detail: str

    def line(self) -> str:
        mark = "OK  " if self.ok else "FAIL"
        return f"[{mark}] {self.name}: {self.detail}"


def check_model(config: Config) -> CheckResult:
    path = Path(config.model_dir)
    if path.is_dir() and (path / "graph" / "HCLr.fst").is_file():
        return CheckResult(True, "Модель Vosk", str(path))
    return CheckResult(
        False,
        "Модель Vosk",
        f"не найдена или неполная: {path}. Запустите install.sh.",
    )


def check_sample_rate(config: Config) -> CheckResult:
    if config.sample_rate in {8000, 16000, 22050, 44100, 48000}:
        return CheckResult(True, "Частота микрофона", f"{config.sample_rate} Гц")
    return CheckResult(
        False,
        "Частота микрофона",
        f"неподдерживаемое значение {config.sample_rate}",
    )


def check_tts(config: Config) -> CheckResult:
    backend = TTS(config).backend()
    if backend == "none":
        return CheckResult(
            False,
            "Голос (TTS)",
            "не найден. На Pi: sudo apt install espeak-ng.",
        )
    names = {
        "sapi": f"Windows SAPI ({config.sapi_voice})",
        "speechd": "RHVoice / Speech Dispatcher",
        "espeak": f"espeak-ng ({config.tts_voice})",
    }
    return CheckResult(True, "Голос (TTS)", names.get(backend, backend))


def check_ollama(config: Config) -> CheckResult:
    if not config.ai_enabled:
        return CheckResult(True, "ИИ", "выключен (обычные команды работают)")
    parsed = urlparse(config.ollama_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return CheckResult(
            False, "ИИ", f"некорректный адрес Ollama: {config.ollama_url}"
        )
    return CheckResult(
        True,
        "ИИ",
        f"{config.ollama_url}, модель {config.ollama_model}",
    )


def check_dirs(config: Config) -> CheckResult:
    try:
        config.data_dir.mkdir(parents=True, exist_ok=True)
        config.protocol_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return CheckResult(False, "Папки данных", str(exc))
    return CheckResult(True, "Папки данных", "доступны")


def check_optional_tools() -> list[CheckResult]:
    results = []
    for tool, name in (
        ("mpv", "Музыка (mpv)"),
        ("yt-dlp", "Поиск песен/видео (yt-dlp)"),
        ("amixer", "Громкость (amixer)"),
    ):
        path = shutil.which(tool)
        results.append(
            CheckResult(
                True,
                name,
                path if path else "не установлен (функция недоступна)",
            )
        )
    return results


def validate(config: Config, voice: bool) -> list[CheckResult]:
    """Проверки, критичные для выбранного режима."""
    results = [
        check_dirs(config),
        check_sample_rate(config),
        check_tts(config),
        check_ollama(config),
    ]
    if voice:
        results.insert(0, check_model(config))
    results.extend(check_optional_tools())
    return results


def critical_failures(results: list[CheckResult]) -> list[CheckResult]:
    return [result for result in results if not result.ok]


def report(results: list[CheckResult]) -> str:
    return "\n".join(result.line() for result in results)
