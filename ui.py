"""Консольный UI Friday в стиле neofetch/Arch: логотип слева, информация справа.

Вся тема — один голубой цвет (ACCENT): рамки, логотип, подписи, подсказки.
"""

from __future__ import annotations

import sys
import threading
import time

from rich import box
from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from audio import has_wake_word
from logo import circle_text
from tts import TTS

ACCENT = "cyan"


def ensure_wake_word(text: str, stem: str = "пятниц") -> str:
    """В консоли можно писать команду без «пятница»."""
    text = text.strip()
    if not text or has_wake_word(text, stem):
        return text
    return f"пятница, {text}"


class FridayUI:
    """Минималистичный текстовый интерфейс: чат + анимация ожидания."""

    def __init__(self, assistant, force_color: bool = False) -> None:
        self.assistant = assistant
        self.config = assistant.config
        self.console = (
            Console(
                force_terminal=True,
                color_system="standard",
                legacy_windows=False,
            )
            if force_color
            else Console()
        )
        self._voice_name = self._detect_voice()

    def _detect_voice(self) -> str:
        backend = TTS(self.config).backend()
        return {
            "sapi": f"Windows SAPI ({self.config.sapi_voice})",
            "speechd": "RHVoice / Speech Dispatcher",
            "espeak": "espeak-ng",
            "none": "не найден",
        }.get(backend, backend)

    def _header(self, phase: float = 0.0, subtitle: str = "консольный режим") -> Panel:
        logo = Text(circle_text(phase=phase), style=f"bold {ACCENT}")
        info = Text(style=ACCENT)
        info.append("FRIDAY\n", style=f"bold {ACCENT}")
        info.append("голосовой ассистент\n", style=f"dim {ACCENT}")
        info.append("ОС: ", style=f"bold {ACCENT}")
        info.append(
            "Windows\n"
            if sys.platform.startswith("win")
            else "Linux / Raspberry Pi\n"
        )
        info.append("ГОЛОС: ", style=f"bold {ACCENT}")
        info.append(self._voice_name + "\n")
        info.append("ИИ: ", style=f"bold {ACCENT}")
        if self.config.ai_enabled:
            info.append(f"{self.config.ollama_model} @ {self.config.ollama_url}\n")
        else:
            info.append("выключен\n", style=f"dim {ACCENT}")
        info.append("ПАМЯТЬ: ", style=f"bold {ACCENT}")
        info.append(self.config.memory_file.name)

        grid = Table.grid(padding=(0, 2))
        grid.add_row(logo, info)
        return Panel(
            grid,
            box=box.ROUNDED,
            border_style=ACCENT,
            title=f"[bold {ACCENT}]Friday[/]",
            subtitle=f"[dim {ACCENT}]{subtitle}[/]",
        )

    def _status(self, phase: float, label: str) -> Table:
        mini = Text(circle_text(radius=4, phase=phase), style=ACCENT)
        dots = "." * (int(phase * 1.5) % 4)
        text = Text(f"{label}{dots}", style=f"bold {ACCENT}")
        grid = Table.grid(padding=(0, 2))
        grid.add_row(mini, text)
        return grid

    def process_animated(self, phrase: str, action=None) -> str | None:
        """Запускает обработку в потоке и крутит логотип, пока ждём."""
        result: dict[str, str | None] = {}
        errors: dict[str, BaseException] = {}

        def work() -> None:
            try:
                result["text"] = (
                    action()
                    if action is not None
                    else self.assistant.process(phrase)
                )
            except BaseException as exc:  # noqa: BLE001
                errors["exc"] = exc

        thread = threading.Thread(target=work, daemon=True)
        with Live(
            console=self.console, transient=True, refresh_per_second=12
        ) as live:
            thread.start()
            phase = 0.0
            while thread.is_alive():
                live.update(self._status(phase, "Думаю"))
                time.sleep(0.08)
                phase += 0.3
            thread.join(timeout=1.0)
        if errors:
            raise errors["exc"]
        return result.get("text")

    def _intro(self) -> None:
        with Live(
            console=self.console, transient=True, refresh_per_second=15
        ) as live:
            for step in range(18):
                live.update(self._header(step * 0.35))
                time.sleep(0.05)

    def banner(self, voice: bool = False) -> None:
        subtitle = "голосовой режим" if voice else "консольный режим"
        self.console.print(self._header(0, subtitle=subtitle))
        if voice:
            self.console.print(
                f"[{ACCENT}]Скажите «Пятница, ...». «Стоп» или «Пятница, стоп» "
                f"прерывает речь. Ctrl+C — выход.[/]\n"
            )
        else:
            self.console.print(
                f"[{ACCENT}]Команды: время, дата, погода Москва, ютуб котики, "
                f"открой ютуб, запусти калькулятор, блокнот, проводник, "
                f"протокол, спроси ..., забудь контекст.[/]\n"
                f"[{ACCENT}]Wake word можно не писать. Выход: exit[/]\n"
            )

    def heard(self, text: str) -> None:
        line = Text("Вы (голос): ", style=f"bold {ACCENT}")
        line.append(text, style=ACCENT)
        self.console.print(line)

    def answer(self, text: str) -> None:
        self.console.print(
            Panel(
                Text(text, style=ACCENT),
                box=box.ROUNDED,
                border_style=ACCENT,
                title=f"[{ACCENT}]Friday[/]",
                title_align="left",
            )
        )

    def status(self, text: str) -> None:
        self.console.print(Text(text, style=f"dim {ACCENT}"))

    def notify_timer(self, message: str) -> None:
        self.console.print(Text(f"⏰ {message}", style=f"bold {ACCENT}"))

    def run(self) -> None:
        if self.console.is_terminal:
            self.console.clear()
            self._intro()
        self.banner(voice=False)
        self.assistant.timer_notifier = self.notify_timer
        while True:
            try:
                line = self.console.input(f"[bold {ACCENT}]Вы > [/]")
            except (EOFError, KeyboardInterrupt):
                self.console.print(f"\n[{ACCENT}]Пока.[/]")
                return
            line = line.strip()
            if not line:
                continue
            if line.lower() in {"exit", "quit", "выход"}:
                self.console.print(f"[{ACCENT}]Пока.[/]")
                return

            phrase = ensure_wake_word(line, self.config.wake_word_stem)
            try:
                response = self.process_animated(phrase)
            except Exception as exc:  # noqa: BLE001
                self.console.print(
                    Panel(
                        Text(f"Ошибка: {exc}", style=ACCENT),
                        border_style=ACCENT,
                    )
                )
                continue
            if response:
                self.answer(response)
