"""Громкость через ALSA (amixer) на Raspberry Pi."""

from __future__ import annotations

import logging
import re
import subprocess

from config import Config

logger = logging.getLogger(__name__)


class VolumeController:
    """Простая обёртка над amixer: get/set/change/mute."""

    def __init__(self, config: Config, runner=subprocess.run) -> None:
        self.config = config
        self.runner = runner

    def get(self) -> int | None:
        result = self._call(["amixer", "sget", self.config.alsa_mixer])
        if result is None:
            return None
        match = re.search(r"\[(\d+)%\]", result.stdout or "")
        return int(match.group(1)) if match else None

    def set(self, percent: int) -> bool:
        percent = max(0, min(100, int(percent)))
        return self._run(f"{percent}%")

    def change(self, delta: int) -> int | None:
        current = self.get()
        if current is None:
            return None
        target = max(0, min(100, current + delta))
        return target if self.set(target) else None

    def mute(self, muted: bool = True) -> bool:
        return self._run("mute" if muted else "unmute")

    def _run(self, value: str) -> bool:
        result = self._call(
            ["amixer", "-q", "sset", self.config.alsa_mixer, value]
        )
        return result is not None and result.returncode == 0

    def _call(self, command: list[str]):
        try:
            return self.runner(
                command, capture_output=True, text=True, timeout=5
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("amixer недоступен: %s", exc)
            return None
