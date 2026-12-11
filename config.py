"""Конфигурация Friday: пути, голос, ИИ и параметры микрофона."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    """Минимальный загрузчик .env без внешних зависимостей."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on", "да"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ[name])
    except (KeyError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


def _env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    if not raw:
        return default
    path = Path(raw).expanduser()
    return path if path.is_absolute() else PROJECT_DIR / path


@dataclass(frozen=True)
class Config:
    """Все настройки в одном месте. Значения по умолчанию безопасны для Pi 4 / 2 ГБ."""

    project_dir: Path = PROJECT_DIR
    model_dir: Path = PROJECT_DIR / "vosk-model-small-ru-0.22"
    data_dir: Path = PROJECT_DIR / "data"
    memory_file: Path = PROJECT_DIR / "memory.json"
    facts_file: Path = PROJECT_DIR / "facts.json"
    protocol_dir: Path = PROJECT_DIR / "protocols"
    notes_file: Path = PROJECT_DIR / "data" / "notes.txt"

    sample_rate: int = 16000
    device_sample_rate: int = 48000
    block_size: int = 32000

    wake_word_stem: str = "пятниц"
    stop_word: str = "стоп"

    tts_voice: str = "ru"
    tts_variant: str = "+f3"
    tts_rate: int = 145
    tts_pitch: int = 70
    tts_amplitude: int = 150
    tts_gap: int = 3
    sapi_voice: str = "Microsoft Irina Desktop"
    sapi_rate: int = 1
    sapi_volume: int = 100

    ai_enabled: bool = False
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "gemma3:4b"
    ollama_fallback_model: str = "qwen2.5:1.5b"
    ai_timeout: float = 60.0
    ai_keep_alive: str = "24h"
    ai_num_predict: int = 80
    ai_temperature: float = 0.4
    ai_context_messages: int = 8

    memory_limit: int = 40
    follow_up_seconds: int = 8
    weather_city: str = "Moscow"
    alsa_mixer: str = "Master"
    browser_binary: str = ""
    tts_url: str = ""
    rhvoice_voice: str = "anna"
    music_dir: Path = PROJECT_DIR / "music"
    radio_url: str = ""

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.protocol_dir.mkdir(parents=True, exist_ok=True)


def load_config() -> Config:
    """Читает .env / переменные окружения и собирает Config."""
    _load_dotenv(PROJECT_DIR / ".env")
    return Config(
        model_dir=_env_path("FRIDAY_MODEL_DIR", PROJECT_DIR / "vosk-model-small-ru-0.22"),
        data_dir=_env_path("FRIDAY_DATA_DIR", PROJECT_DIR / "data"),
        memory_file=_env_path("FRIDAY_MEMORY_FILE", PROJECT_DIR / "memory.json"),
        facts_file=_env_path("FRIDAY_FACTS_FILE", PROJECT_DIR / "facts.json"),
        protocol_dir=_env_path("FRIDAY_PROTOCOL_DIR", PROJECT_DIR / "protocols"),
        notes_file=_env_path("FRIDAY_NOTES_FILE", PROJECT_DIR / "data" / "notes.txt"),
        sample_rate=_env_int("FRIDAY_SAMPLE_RATE", 16000),
        device_sample_rate=_env_int("FRIDAY_DEVICE_SAMPLE_RATE", 48000),
        block_size=_env_int("FRIDAY_BLOCK_SIZE", 32000),
        wake_word_stem=os.environ.get("FRIDAY_WAKE_WORD_STEM", "пятниц"),
        stop_word=os.environ.get("FRIDAY_STOP_WORD", "стоп"),
        tts_voice=os.environ.get("FRIDAY_TTS_VOICE", "ru"),
        tts_variant=os.environ.get("FRIDAY_TTS_VARIANT", "+f3"),
        tts_rate=_env_int("FRIDAY_TTS_RATE", 145),
        tts_pitch=_env_int("FRIDAY_TTS_PITCH", 70),
        tts_amplitude=_env_int("FRIDAY_TTS_AMPLITUDE", 150),
        tts_gap=_env_int("FRIDAY_TTS_GAP", 3),
        sapi_voice=os.environ.get(
            "FRIDAY_SAPI_VOICE", "Microsoft Irina Desktop"
        ),
        sapi_rate=_env_int("FRIDAY_SAPI_RATE", 1),
        sapi_volume=_env_int("FRIDAY_SAPI_VOLUME", 100),
        ai_enabled=_env_bool("FRIDAY_AI_ENABLED", False),
        ollama_url=os.environ.get("FRIDAY_OLLAMA_URL", "http://127.0.0.1:11434"),
        ollama_model=os.environ.get("FRIDAY_OLLAMA_MODEL", "gemma3:4b"),
        ollama_fallback_model=os.environ.get(
            "FRIDAY_OLLAMA_FALLBACK_MODEL", "qwen2.5:1.5b"
        ),
        ai_timeout=_env_float("FRIDAY_AI_TIMEOUT", 60.0),
        ai_keep_alive=os.environ.get("FRIDAY_AI_KEEP_ALIVE", "24h"),
        ai_num_predict=_env_int("FRIDAY_AI_NUM_PREDICT", 80),
        ai_temperature=_env_float("FRIDAY_AI_TEMPERATURE", 0.7),
        ai_context_messages=_env_int("FRIDAY_AI_CONTEXT_MESSAGES", 8),
        memory_limit=_env_int("FRIDAY_MEMORY_LIMIT", 40),
        follow_up_seconds=_env_int("FRIDAY_FOLLOW_UP_SECONDS", 8),
        weather_city=os.environ.get("FRIDAY_WEATHER_CITY", "Moscow"),
        alsa_mixer=os.environ.get("FRIDAY_ALSA_MIXER", "Master"),
        browser_binary=os.environ.get("FRIDAY_BROWSER", ""),
        tts_url=os.environ.get("FRIDAY_TTS_URL", "").rstrip("/"),
        rhvoice_voice=os.environ.get("FRIDAY_RHVOICE_VOICE", "anna"),
        music_dir=_env_path("FRIDAY_MUSIC_DIR", PROJECT_DIR / "music"),
        radio_url=os.environ.get("FRIDAY_RADIO_URL", ""),
    )
