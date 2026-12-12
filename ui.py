"""Консольный UI Friday в стиле neofetch/Arch: логотип слева, информация справа.

Всё голубое, кроме вопросов пользователя, ответов Friday и статусных логов —
они серые.
"""

from __future__ import annotations

import platform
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
from system import SystemReporter
from tts import TTS

ACCENT = "cyan"
MUTED = "grey62"


def ensure_wake_word(text: str, stem: str = "пятниц") -> str:
    """В консоли можно писать команду без «пятница»."""
    text = text.strip()
    if not text or has_wake_word(text, stem):
        return text
    return f"пятница, {text}"


class FridayUI:
    """Текстовый интерфейс в стиле neofetch: чат + анимация ожидания."""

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
        self._reporter = SystemReporter()
        self._voice_name = self._detect_voice()
        self._history: list[str] = []
        self._history_index = 0

    def _detect_voice(self) -> str:
        backend = TTS(self.config).backend()
        return {
            "remote": f"Удалённый ({self.config.tts_url})",
            "sapi": f"Windows SAPI ({self.config.sapi_voice})",
            "speechd": "RHVoice / Speech Dispatcher",
            "espeak": "espeak-ng",
            "none": "не найден",
        }.get(backend, backend)

    def _header(self, phase: float = 0.0, subtitle: str = "консольный режим") -> Panel:
        logo = Text(circle_text(phase=phase), style=f"bold {ACCENT}")
        info = Text(style=ACCENT)

        info.append("FRIDAY\n", style=f"bold {ACCENT}")
        info.append("голосовой ассистент для Raspberry Pi\n", style=f"dim {ACCENT}")
        info.append("──────────────────────────────\n", style=f"dim {ACCENT}")

        uname = platform.uname()
        info.append("  ОС: ", style=f"bold {ACCENT}")
        info.append(f"{uname.system} {uname.machine}\n")
        info.append("  ПИТОН: ", style=f"bold {ACCENT}")
        info.append(f"{platform.python_version()}\n")
        info.append("  ГОЛОС: ", style=f"bold {ACCENT}")
        info.append(self._voice_name + "\n")
        info.append("  ИИ: ", style=f"bold {ACCENT}")
        if self.config.ai_enabled:
            info.append(f"{self.config.ollama_model} @ {self.config.ollama_url}\n")
        else:
            info.append("выключен\n", style=f"dim {ACCENT}")

        ip = self._reporter.ip_address()
        info.append("  СЕТЬ: ", style=f"bold {ACCENT}")
        info.append((ip or "не подключена") + "\n")
        memory = self._reporter.memory_mb()
        info.append("  ПАМЯТЬ: ", style=f"bold {ACCENT}")
        info.append(
            f"{memory} МБ занято" if memory is not None else "неизвестно"
        )
        info.append("\n")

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
        text = Text(f"{label}{dots}", style=f"bold {MUTED}")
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
                Panel(
                    Text(
                        "ВРЕМЯ / ДАТА  ·  ПОГОДА  ·  ЮТУБ / САЙТЫ  ·  МУЗЫКА / РАДИО\n"
                        "ТАЙМЕРЫ / БУДИЛЬНИКИ  ·  ГРОМКОСТЬ  ·  ПРОТОКОЛ\n"
                        "СПРОСИ ...  ·  ЗАПОМНИ ...  ·  ЧТО УМЕЕШЬ  ·  ПОВТОРИ\n"
                        "помолчи ...  ·  ВКЛЮЧИ ВИДЕО ...  ·  ЗАКРОЙ ЮТУБ",
                        style=ACCENT,
                        justify="center",
                    ),
                    box=box.ROUNDED,
                    border_style=ACCENT,
                    title=f"[{ACCENT}]КОМАНДЫ[/]",
                    title_align="center",
                )
            )
            self.console.print(
                f"[{ACCENT}]Wake word можно не писать. Стрелка вверх — "
                f"предыдущая команда. Выход: exit[/]\n"
            )

    def heard(self, text: str) -> None:
        line = Text("Вы (голос): ", style=f"bold {MUTED}")
        line.append(text, style=MUTED)
        self.console.print(line)

    def answer(self, text: str) -> None:
        self.console.print(
            Panel(
                Text(text, style=MUTED),
                box=box.ROUNDED,
                border_style=MUTED,
                title=f"[{MUTED}]FRIDAY[/]",
                title_align="left",
            )
        )

    def status(self, text: str) -> None:
        self.console.print(Text(text, style=f"dim {MUTED}"))

    def notify_timer(self, message: str) -> None:
        self.console.print(Text(f"⏰ {message}", style=f"bold {MUTED}"))

    def _read_input(self) -> str:
        """Читает ввод со стрелкой вверх по истории."""
        line = self.console.input(f"[bold {ACCENT}]Вы > [/]")
        line = line.strip()
        if line and (not self._history or line != self._history[-1]):
            self._history.append(line)
        self._history_index = len(self._history)
        return line

    def run(self) -> None:
        if self.console.is_terminal:
            self.console.clear()
            self._intro()
        self.banner(voice=False)
        self.assistant.timer_notifier = self.notify_timer
        while True:
            try:
                line = self._read_input()
            except (EOFError, KeyboardInterrupt):
                self.console.print(f"\n[{MUTED}]Пока.[/]")
                return
            if not line:
                continue
            if line.lower() in {"exit", "quit", "выход"}:
                self.console.print(f"[{MUTED}]Пока.[/]")
                return

            phrase = ensure_wake_word(line, self.config.wake_word_stem)
            try:
                response = self.process_animated(phrase)
            except Exception as exc:  # noqa: BLE001
                self.console.print(
                    Panel(
                        Text(f"Ошибка: {exc}", style=MUTED),
                        border_style=MUTED,
                    )
                )
                continue
            if response:
                self.answer(response)
