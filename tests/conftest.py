"""Общие фикстуры тестов: изолированные пути и конфиг."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(
        project_dir=tmp_path,
        model_dir=tmp_path / "model",
        data_dir=tmp_path / "data",
        memory_file=tmp_path / "memory.json",
        facts_file=tmp_path / "facts.json",
        protocol_dir=tmp_path / "protocols",
        notes_file=tmp_path / "data" / "notes.txt",
        music_dir=tmp_path / "music",
        ai_enabled=False,
    )
