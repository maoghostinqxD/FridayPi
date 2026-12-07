"""Запись протокола разговора в Markdown-файл."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable


class ProtocolRecorder:
    """Включается/выключается командой «протокол» и пишет реплики в файл."""

    def __init__(
        self,
        directory: Path,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.directory = Path(directory)
        self.clock = clock
        self.active = False
        self.path: Path | None = None

    def start(self) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        now = self.clock()
        self.path = self.directory / f"protocol-{now:%Y-%m-%d_%H-%M-%S}.md"
        self.path.write_text(
            f"# Протокол Friday от {now:%d.%m.%Y %H:%M:%S}\n\n",
            encoding="utf-8",
        )
        self.active = True
        return self.path

    def stop(self) -> Path | None:
        self.active = False
        return self.path

    def toggle(self) -> tuple[bool, Path | None]:
        if self.active:
            return False, self.stop()
        return True, self.start()

    def record(self, role: str, text: str) -> None:
        if not self.active or self.path is None or not text.strip():
            return
        prefix = {"user": "**Вы:**", "assistant": "**Friday:**"}.get(
            role, f"**{role}:**"
        )
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(f"- `{self.clock():%H:%M:%S}` {prefix} {text.strip()}\n")
