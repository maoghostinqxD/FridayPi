"""Проверки конфигурации: валидация и doctor."""

import dataclasses

from config import Config
from health import (
    check_model,
    check_ollama,
    check_sample_rate,
    critical_failures,
    validate,
)


def test_check_model_ok(config) -> None:
    config.model_dir.mkdir(parents=True)
    (config.model_dir / "graph").mkdir()
    (config.model_dir / "graph" / "HCLr.fst").touch()
    assert check_model(config).ok


def test_check_model_missing(config) -> None:
    assert not check_model(config).ok


def test_check_sample_rate(config) -> None:
    assert check_sample_rate(config).ok
    bad = dataclasses.replace(config, sample_rate=12345)
    assert not check_sample_rate(bad).ok


def test_check_ollama_disabled(config) -> None:
    assert check_ollama(config).ok
    bad = dataclasses.replace(
        config, ai_enabled=True, ollama_url="not-a-url"
    )
    assert not check_ollama(bad).ok


def test_validate_text_mode(config) -> None:
    results = validate(config, voice=False)
    assert not critical_failures(results)


def test_validate_voice_mode_requires_model(config) -> None:
    results = validate(config, voice=True)
    assert any(not result.ok for result in results)
