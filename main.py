"""Friday — локальный голосовой ассистент для Raspberry Pi 4 / 2 ГБ.

Только локальные команды. Никакого ИИ, никаких сетевых запросов на ответ.
Wake word: «пятница» в любой форме. «Стоп» прерывает речь.
"""

from __future__ import annotations

import argparse
import dataclasses
import logging
import queue
import shutil
import sys
import threading
import time
from pathlib import Path

from audio import (
    AudioError,
    VoskListener,
    has_wake_word,
    is_stop_command,
    starts_with_wake_word,
    strip_wake_word,
)
from commands import CommandRouter
from config import Config, load_config
from conversation import Conversation
from facts_base import find_topic, get_fact
from memory import FactStore, Memory
from numerals import parse_duration
from protocols import ProtocolRecorder
from timers import TimerItem, TimerManager, format_duration
from tts import TTS

logger = logging.getLogger("friday")


class Assistant:
    """Локальный цикл: wake word -> команда -> ответ. Без ИИ."""

    def __init__(
        self,
        config: Config,
        tts: TTS,
        memory: Memory,
        protocols: ProtocolRecorder,
        router: CommandRouter,
        listener: VoskListener | None = None,
        timers: TimerManager | None = None,
        facts: FactStore | None = None,
        conversation: Conversation | None = None,
    ) -> None:
        self.config = config
        self.tts = tts
        self.memory = memory
        self.protocols = protocols
        self.router = router
        self.listener = listener
        self.timer_queue: queue.Queue[str] = queue.Queue()
        self.timer_notifier = None
        self.last_response: str | None = None
        self.muted_until = 0.0
        self._muted = False
        self._speaking = False
        self._speaking_lock = threading.Lock()
        self.timers = timers
        self.facts = facts
        self.conversation = conversation
        if timers is not None:
            timers.on_fire = self._timer_fired
            timers.start()

    def process(self, text: str) -> str | None:
        """Обрабатывает фразу. None — молчать (нет wake word)."""
        text = (text or "").strip()
        if not text or not has_wake_word(text, self.config.wake_word_stem):
            return None
        command = strip_wake_word(text, self.config.wake_word_stem)
        if not command:
            return "Слушаю."
        if self.protocols.active:
            self.protocols.record("user", command)

        if self._is_repeat(command):
            return self.last_response or "Я ещё ничего не сказала."
        if self._muted and not self._is_unmute(command):
            return None
        if self._is_mute(command):
            self._muted = True
            if self.listener is not None:
                self.listener.mute(True)
            self.muted_until = float("inf")
            return "Микрофон выключен."
        if self._is_unmute(command):
            self._muted = False
            if self.listener is not None:
                self.listener.mute(False)
            self.muted_until = 0.0
            return "Микрофон включён."

        # Уточнение по последней теме — до роутера.
        if self.conversation is not None and self.conversation.is_followup(command):
            fact = self.conversation.follow_up(command)
            if fact:
                self.last_response = fact
                if self.protocols.active:
                    self.protocols.record("assistant", fact)
                return fact

        # Локальная база фактов — мгновенно.
        topic = find_topic(command)
        if topic:
            if self.conversation is not None:
                self.conversation.respond(command)
            fact = get_fact(topic)
            if fact:
                self.last_response = fact
                if self.protocols.active:
                    self.protocols.record("assistant", fact)
                return fact

        result = self.router.handle(command)
        response = result.spoken if result.handled else "Я не знаю ответа на этот вопрос."

        if response and self.protocols.active:
            self.protocols.record("assistant", response)
        if response:
            logger.info('\x1b[90mОтвет: "%s"\x1b[0m', response)
            self.last_response = response
        return response

    @staticmethod
    def _is_repeat(text: str) -> bool:
        clean = " ".join(
            word for word in text.lower().replace("ё", "е").split()
            if word.isalnum()
        )
        return clean.startswith("повтори") or clean in {
            "что ты сказала", "скажи еще раз"
        }

    @staticmethod
    def _is_mute(text: str) -> bool:
        clean = " ".join(
            word for word in text.lower().replace("ё", "е").split()
            if word.isalnum()
        )
        return clean.startswith(
            ("помолчи", "молчи", "замолчи", "тишина", "выключи микрофон", "выключите микрофон")
        )

    def _drain_timers(self, ui=None) -> None:
        while True:
            try:
                message = self.timer_queue.get_nowait()
            except queue.Empty:
                return
            if ui is not None:
                ui.status(message)
            self.speak(message)

    def _timer_fired(self, item: TimerItem) -> None:
        message = (
            f"Будильник на {item.due:%H:%M}!"
            if item.kind == "alarm"
            else f"Таймер сработал: {item.label}!"
        )
        if self.timer_notifier is not None:
            self.timer_notifier(message)
        else:
            self.timer_queue.put(message)

    @staticmethod
    def _is_unmute(text: str) -> bool:
        clean = " ".join(
            word for word in text.lower().replace("ё", "е").split()
            if word.isalnum()
        )
        return clean.startswith(("включи микрофон", "включите микрофон", "говоря"))

    def speak(self, text: str) -> bool:
        """Озвучивает ответ, прерывая его по «стоп»."""
        if not text:
            return True
        if self.listener is None:
            return self.tts.speak(text)
        outcome: dict[str, bool] = {}

        def run_tts() -> None:
            outcome["ok"] = self.tts.speak(text)

        worker = threading.Thread(target=run_tts, daemon=True)
        worker.start()
        interrupted = False
        while worker.is_alive():
            try:
                heard = self.listener.next_text(timeout=0.2)
            except AudioError:
                self.tts.stop()
                raise
            if heard and is_stop_command(heard, self.config.stop_word):
                self.tts.stop()
                interrupted = True
                break
            # Всё остальное во время речи выбрасываем: это эхо Friday
            # или посторонние голоса (Discord, телевизор).
        worker.join(timeout=2.0)
        return bool(outcome.get("ok")) and not interrupted

    def run_text(self) -> None:
        self.timer_notifier = lambda message: print(f"\n⏰ {message}")
        print("Текстовый режим Friday. Выход: exit.")
        while True:
            try:
                line = input("Вы: ")
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if line.strip().lower() in {"exit", "quit", "выход"}:
                return
            response = self.process(line)
            if response:
                print(f"Friday: {response}")

    def run_voice(self, ui=None) -> None:
        if self.listener is None:
            raise AudioError("Голосовой режим недоступен без микрофона")
        self.listener.start()
        self.listener.wait_ready()
        if ui is None:
            print("Friday слушает. Скажите «Пятница, ...». Ctrl+C — выход.")
        else:
            ui.banner(voice=True)
        self.tts.speak("Готов к работе.")
        # Реагируем ТОЛЬКО на фразу, начинающуюся с «пятница».
        # Никакого follow-up: посторонний разговор и Discord не должны
        # вызывать ответы.
        try:
            while True:
                self._drain_timers(ui)
                text = self.listener.next_text(timeout=0.25)
                if not text or not text.strip():
                    continue
                text = text.strip()
                if self.listener.muted:
                    continue
                if not starts_with_wake_word(
                    text, self.config.wake_word_stem
                ):
                    continue
                response = self.process(text)
                if response:
                    if ui is not None:
                        ui.answer(response)
                    # Пока говорим, игнорируем всё, кроме «стоп» —
                    # включая собственное эхо и голоса в Discord.
                    with self._speaking_lock:
                        self._speaking = True
                    self.speak(response)
                    with self._speaking_lock:
                        self._speaking = False
                    self.listener.flush()
        finally:
            self.listener.stop()
            if self.timers is not None:
                self.timers.stop()


def build_assistant(config: Config, voice: bool) -> Assistant:
    config.ensure_dirs()
    memory = Memory(config.memory_file, config.memory_limit)
    protocols = ProtocolRecorder(config.protocol_dir)
    timers = TimerManager(storage=config.data_dir / "timers.json")
    facts = FactStore(config.facts_file)
    conversation = Conversation()
    router = CommandRouter(config, memory, protocols, timers=timers, facts=facts)
    tts = TTS(config)
    listener = VoskListener(config) if voice else None
    return Assistant(
        config, tts, memory, protocols, router, listener,
        timers=timers, facts=facts, conversation=conversation,
    )


def build_ui(assistant: Assistant, force_color: bool = False):
    try:
        from ui import FridayUI
    except ImportError:
        logger.warning("rich не установлен")
        return None
    return FridayUI(assistant, force_color=force_color)


def check_audio(config: Config) -> int:
    tts = TTS(config)
    print(f"TTS backend: {tts.backend()}")
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        print(f"sounddevice: НЕДОСТУПЕН ({exc})")
        return 1
    print(sd.query_devices())
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Friday — локальный ассистент")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--text", action="store_true")
    mode.add_argument("--ui", action="store_true")
    parser.add_argument("--color", action="store_true")
    parser.add_argument("--no-ui", action="store_true")
    parser.add_argument("--check-audio", action="store_true")
    parser.add_argument("--doctor", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--model", type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = parse_args(argv)
    config = load_config()
    if args.model:
        config = dataclasses.replace(config, model_dir=args.model)
    if args.check_audio:
        return check_audio(config)
    if args.doctor or args.selftest:
        from doctor import doctor, selftest
        return doctor(config) if args.doctor else selftest(config)

    assistant = build_assistant(config, voice=not (args.text or args.ui))
    try:
        if args.ui:
            ui = build_ui(assistant, force_color=args.color)
            if ui is None:
                return 1
            ui.run()
        elif args.text:
            assistant.run_text()
        else:
            ui = None if args.no_ui else build_ui(assistant, force_color=args.color)
            assistant.run_voice(ui=ui)
    except AudioError as exc:
        logger.error("Аудио: %s", exc)
        return 1
    except KeyboardInterrupt:
        print("\nПока.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
