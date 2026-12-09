"""Диагностика Friday: `--doctor` и `--selftest`."""

from __future__ import annotations

import json
import shutil
import sys
import time
import urllib.request

from audio import VoskListener
from config import Config
from health import (
    CheckResult,
    critical_failures,
    report as report_checks,
    validate,
)
from tts import TTS


def check_ollama_live(config: Config, timeout: float = 4.0) -> CheckResult:
    if not config.ai_enabled:
        return CheckResult(True, "Ollama API", "ИИ выключен")
    url = config.ollama_url.rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        names = [model.get("name", "") for model in data.get("models", [])]
    except (OSError, ValueError) as exc:
        return CheckResult(False, "Ollama API", f"недоступна: {exc}")
    if config.ollama_model not in names:
        return CheckResult(
            False,
            "Ollama API",
            f"модель {config.ollama_model} не найдена; есть: {', '.join(names) or 'нет'}",
        )
    return CheckResult(True, "Ollama API", f"модель {config.ollama_model} готова")


def check_audio_devices(config: Config) -> CheckResult:
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        return CheckResult(False, "Микрофон", f"sounddevice недоступен: {exc}")
    inputs = [
        device
        for device in sd.query_devices()
        if device.get("max_input_channels", 0) > 0
    ]
    if not inputs:
        return CheckResult(False, "Микрофон", "устройства ввода не найдены")
    names = ", ".join(str(device["name"]) for device in inputs[:3])
    return CheckResult(True, "Микрофон", f"{len(inputs)} шт.: {names}")


def doctor(config: Config, voice: bool = True) -> int:
    """Полная проверка: конфиг, сеть, аудио. 0 — всё хорошо."""
    results = validate(config, voice=voice)
    results.append(check_ollama_live(config))
    if voice:
        results.append(check_audio_devices(config))
    print(report_checks(results))
    failures = critical_failures(results)
    print(
        "\nИтог: готово к запуску."
        if not failures
        else f"\nИтог: проблем — {len(failures)}."
    )
    return 0 if not failures else 1


def selftest(config: Config) -> int:
    """Быстрая проверка микрофона и голоса с таймаутом."""
    print("Проверка микрофона (3 секунды)...")
    try:
        listener = VoskListener(config)
        listener.start()
        listener.wait_ready(timeout=30)
        time.sleep(3)
        listener.stop()
        print("[OK  ] Микрофон читает аудио.")
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] Микрофон: {exc}")
        return 1

    tts = TTS(config)
    if not tts.available:
        print("[FAIL] Голос не найден.")
        return 1
    text = "Пятница на связи. Проверка голоса."
    print(f"Проверка голоса: {text}")
    try:
        ok = tts.speak(text)
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] Голос: {exc}")
        return 1
    if not ok:
        print("[FAIL] Голос не воспроизвёл фразу.")
        return 1
    print("[OK  ] Голос работает.")
    print("Самопроверка пройдена.")
    return 0
