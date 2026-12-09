"""Статус Raspberry Pi и безопасные системные команды Friday."""

from __future__ import annotations

import logging
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


class SystemReporter:
    """Отвечает на вопросы о температуре, памяти и сети."""

    def __init__(self, runner=subprocess.run) -> None:
        self.runner = runner

    def cpu_temperature(self) -> float | None:
        candidates = [
            Path("/sys/class/thermal/thermal_zone0/temp"),
            Path("/sys/class/hwmon/hwmon0/temp1_input"),
        ]
        for path in candidates:
            try:
                return int(path.read_text().strip()) / 1000
            except (OSError, ValueError):
                continue
        return None

    def memory_mb(self) -> int | None:
        try:
            info = Path("/proc/meminfo").read_text(encoding="utf-8").splitlines()
        except OSError:
            return None
        values = {}
        for line in info:
            key, _, rest = line.partition(":")
            values[key] = rest.strip().split()[0] if rest.strip() else ""
        try:
            total = int(values["MemTotal"])
            available = int(values.get("MemAvailable", values["MemFree"]))
        except (KeyError, ValueError, IndexError):
            return None
        return (total - available) // 1024

    def ip_address(self) -> str | None:
        if sys.platform.startswith("win"):
            result = self._run(
                ["powershell", "-NoProfile", "-Command",
                 "(Get-NetIPAddress -AddressFamily IPv4 | "
                 "Where-Object {$_.IPAddress -notlike '127.*' -and "
                 "$_.IPAddress -notlike '169.254*'} | "
                 "Select-Object -First 1).IPAddress"]
            )
            return (result.stdout or "").strip() or None if result else None
        result = self._run(["hostname", "-I"])
        return (result.stdout or "").split()[0] or None if result else None

    def disk_free_gb(self) -> float | None:
        try:
            usage = shutil.disk_usage(str(Path.home()))
        except OSError:
            return None
        return round(usage.free / (1024 ** 3), 1)

    def report(self) -> str:
        parts = [f"Платформа: {platform.system()} {platform.machine()}."]
        temp = self.cpu_temperature()
        if temp is not None:
            parts.append(f"Температура: {temp:.0f} градусов.")
        memory = self.memory_mb()
        if memory is not None:
            parts.append(f"Память: {memory} мегабайт занято.")
        ip = self.ip_address()
        if ip:
            parts.append(f"Сеть: {ip}.")
        free = self.disk_free_gb()
        if free is not None:
            parts.append(f"Свободно на диске: {free} гигабайт.")
        return " ".join(parts)

    def _run(self, command: list[str]):
        try:
            return self.runner(
                command, capture_output=True, text=True, timeout=5
            )
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning("Команда %s недоступна: %s", command[0], exc)
            return None


def _is_root() -> bool:
    return not hasattr(os, "geteuid") or os.geteuid() == 0


class SystemController:
    """Перезагрузка и выключение Pi с подтверждением."""

    def __init__(self, runner=subprocess.run, dry_run: bool | None = None) -> None:
        self.runner = runner
        self.dry_run = (
            dry_run if dry_run is not None else not sys.platform.startswith("linux")
        )

    def reboot(self) -> bool:
        return self._run("reboot")

    def shutdown(self) -> bool:
        return self._run("poweroff")

    def _run(self, command: str) -> bool:
        if self.dry_run:
            return True
        if not sys.platform.startswith("linux"):
            return True
        if not _is_root():
            return False
        try:
            self.runner(
                [command], capture_output=True, text=True, timeout=10
            )
            return True
        except (OSError, subprocess.SubprocessError):
            return False
