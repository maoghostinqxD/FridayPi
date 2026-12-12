"""Friday — голосовой ассистент для Raspberry Pi 4 / 2 ГБ.

Голос: Windows SAPI / RHVoice / espeak-ng. Распознавание: Vosk (small ru).
ИИ: Ollama на ПК по LAN. Без GUI. Wake word: «пятница» в любой форме.
«Стоп» или «пятница, стоп» прерывает речь.
"""

from __future__ import annotations

import argparse
import dataclasses
import logging
import queue
import re
import shutil
import sys
import threading
import time
from pathlib import Path

from ai import AIError, OllamaAI
from audio import (
    AudioError,
    VoskListener,
    has_wake_word,
    is_stop_command,
    normalize,
    strip_wake_word,
)
from commands import CommandRouter
from config import Config, load_config
from conversation import Conversation
from memory import FactStore, Memory
from numerals import parse_duration
from protocols import ProtocolRecorder
from timers import TimerItem, TimerManager, format_duration
from tts import TTS

logger = logging.getLogger("friday")

_SENTENCE_BOUNDARY = re.compile(r"[.!?…](?=\s)|\n")


class Assistant:
    """Связывает wake word, команды, ИИ, память, протокол и озвучку."""

    def __init__(
        self,
        config: Config,
        tts: TTS,
        memory: Memory,
        protocols: ProtocolRecorder,
        router: CommandRouter,
        ai: OllamaAI,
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
        self.ai = ai
        self.listener = listener
        self.timer_queue: queue.Queue[str] = queue.Queue()
        self.timer_notifier = None
        self._stream_spoken = False
        self.last_response: str | None = None
        self.muted_until = 0.0
        self.timers = timers
        self.facts = facts
        self.conversation = conversation
        if timers is not None:
            timers.on_fire = self._timer_fired
            timers.start()

    def process(
        self, text: str, stream_sink=None
    ) -> str | None:
        """Обрабатывает фразу. None — молчать (нет wake word)."""
        text = (text or "").strip()
        if not text or not has_wake_word(text, self.config.wake_word_stem):
            return None
        command = strip_wake_word(text, self.config.wake_word_stem)
        if not command:
            return "Слушаю."
        if self.protocols.active:
            self.protocols.record("user", command)
        # Сначала проверяем уточнение по уже сохранённой теме,
        # затем запоминаем новую тему из фразы.
        is_followup = (
            self.conversation is not None
            and self.conversation.is_followup(command)
        )
        if is_followup:
            fact = self.conversation.follow_up(command)
            if fact:
                self.last_response = fact
                if self.protocols.active:
                    self.protocols.record("assistant", fact)
                return fact
        if self.conversation is not None:
            self.conversation.respond(command)
        result = self.router.handle(command)
        question = result.ai_query
        if self.conversation is not None:
            topic_question = question or command
            fact = self.conversation.fact_for(topic_question)
            if fact:
                self.last_response = fact
                if self.protocols.active:
                    self.protocols.record("assistant", fact)
                return fact
        if self._is_repeat(command):
            return self.last_response or "Я ещё ничего не сказала."
        if self.listener is not None and self._is_mute(command):
            seconds = parse_duration(command) or 300
            self.muted_until = time.monotonic() + seconds
            message = f"Молчу: {format_duration(seconds)}."
            self.last_response = message
            return message
        result = self.router.handle(command)
        if result.ai_query is not None:
            response = self._ask_ai(result.ai_query, stream_sink)
        elif result.handled:
            response = result.spoken
        else:
            # Неизвестная команда: может быть уточнение по последней теме.
            follow_up = (
                self.conversation.follow_up(command)
                if self.conversation is not None
                else None
            )
            response = follow_up or self._ask_ai(command, stream_sink)
        if response and self.protocols.active:
            self.protocols.record("assistant", response)
        if response:
            logger.info('\x1b[90mОтвет: "%s"\x1b[0m', response)
            self.last_response = response
        return response

    @staticmethod
    def _is_repeat(text: str) -> bool:
        clean = normalize(text)
        return clean.startswith("повтори") or clean in {
            "что ты сказала",
            "скажи еще раз",
        }

    @staticmethod
    def _is_mute(text: str) -> bool:
        return normalize(text).startswith(
            ("помолчи", "молчи", "замолчи", "тишина")
        )

    def _fact_note(self) -> str | None:
        facts = self.facts.all() if self.facts else []
        parts = []
        if facts:
            parts.append("Известные факты о пользователе: " + "; ".join(facts) + ".")
        if self.conversation is not None:
            from facts_base import build_fact_prompt, find_topic

            topic = self.conversation.topic
            if topic:
                ground = build_fact_prompt(topic)
                if ground:
                    parts.append(ground)
        return " ".join(parts) if parts else None

    def _ask_ai(self, question: str, stream_sink=None) -> str:
        if not self.ai.enabled:
            return "ИИ выключен. Включите FRIDAY_AI_ENABLED=1 в файле .env."
        if stream_sink is not None:
            return self._ask_ai_streaming(question, stream_sink)
        self.memory.add("user", question)
        try:
            answer = self.ai.ask(
                self.memory.context(limit=self.config.ai_context_messages),
                extra_system=self._fact_note(),
            )
        except AIError as exc:
            self.memory.drop_last()
            logger.warning("ИИ недоступен: %s", exc)
            return f"Не получилось спросить ИИ: {exc}"
        self.memory.add("assistant", answer)
        return answer

    def _ask_ai_streaming(self, question: str, sink) -> str:
        """Стриминг Ollama: каждое готовое предложение сразу уходит в TTS."""
        self.memory.add("user", question)
        chunks: list[str] = []
        buffer = ""
        interrupted = False
        stream = self.ai.ask_stream(
            self.memory.context(limit=self.config.ai_context_messages),
            extra_system=self._fact_note(),
        )
        try:
            for delta in stream:
                chunks.append(delta)
                buffer += delta
                while True:
                    match = _SENTENCE_BOUNDARY.search(buffer)
                    if match is None:
                        break
                    end = match.end()
                    sentence = buffer[:end].strip()
                    buffer = buffer[end:]
                    if sentence and not sink(sentence):
                        interrupted = True
                        break
                if interrupted:
                    break
            if not interrupted:
                tail = buffer.strip()
                if tail:
                    sink(tail)
        except AIError as exc:
            self.memory.drop_last()
            logger.warning("ИИ недоступен: %s", exc)
            return f"Не получилось спросить ИИ: {exc}"
        finally:
            close = getattr(stream, "close", None)
            if close is not None:
                close()
        answer = "".join(chunks).strip()
        if answer:
            self.memory.add("assistant", answer)
        return answer

    def _speak_stream_sentence(self, sentence: str) -> bool:
        self._stream_spoken = True
        return self.speak(sentence)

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
        if item.kind == "alarm":
            message = f"Будильник на {item.due:%H:%M}!"
        else:
            message = f"Таймер сработал: {item.label}!"
        if self.timer_notifier is not None:
            self.timer_notifier(message)
        else:
            self.timer_queue.put(message)

    def speak(self, text: str) -> bool:
        """Озвучивает ответ, слушая микрофон на предмет «стоп».

        Возвращает False, если речь прервали или TTS не сработал.
        """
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
            if heard is None:
                continue
            if is_stop_command(heard, self.config.stop_word):
                self.tts.stop()
                interrupted = True
                break
            # Остальное, услышанное во время речи, игнорируем:
            # микрофон часто ловит эхо самого TTS.
        worker.join(timeout=2.0)
        return bool(outcome.get("ok")) and not interrupted

    def run_text(self) -> None:
        """Текстовый режим для проверки логики на ПК (без микрофона)."""
        self.timer_notifier = lambda message: print(f"\n⏰ {message}")
        print(
            "Текстовый режим Friday. Фраза должна начинаться с «пятница».\n"
            "Примеры: «пятница, время», «пятница, спроси кто ты».\n"
            "Выход: exit."
        )
        while True:
            try:
                line = input("Вы: ")
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if line.strip().lower() in {"exit", "quit", "выход"}:
                break
            response = self.process(line)
            if response:
                print(f"Friday: {response}")

    def run_voice(self, ui=None) -> None:
        """Голосовой цикл: микрофон → wake word → команда → ответ."""
        if self.listener is None:
            raise AudioError("Голосовой режим недоступен без микрофона")
        self.listener.start()
        self.listener.wait_ready()
        if ui is None:
            print("Friday слушает. Скажите «Пятница, ...». Ctrl+C — выход.")
        else:
            ui.banner(voice=True)
        # Дать понять, что Friday проснулась и можно говорить.
        self.tts.speak("Пятница на связи. Слушаю вас.")
        follow_up_until = 0.0
        try:
            while True:
                self._drain_timers(ui)
                text = self.listener.next_text(timeout=1.0)
                if text is None:
                    continue
                text = text.strip()
                if not text:
                    continue
                has_wake = has_wake_word(text, self.config.wake_word_stem)
                if time.monotonic() < self.muted_until:
                    if not has_wake:
                        continue
                    self.muted_until = 0.0
                in_follow_up = time.monotonic() <= follow_up_until
                if not has_wake and not in_follow_up:
                    continue
                follow_up_until = 0.0
                phrase = (
                    text if has_wake else f"пятница, {text}"
                )
                if ui is not None:
                    ui.heard(text)
                self._stream_spoken = False
                action = lambda: self.process(  # noqa: E731
                    phrase, stream_sink=self._speak_stream_sentence
                )
                if ui is None:
                    response = action()
                else:
                    response = ui.process_animated(text, action=action)
                if response:
                    if ui is not None:
                        ui.answer(response)
                    if not self._stream_spoken:
                        if ui is not None:
                            ui.status(
                                "Говорю. Скажите «стоп», чтобы прервать."
                            )
                        self.speak(response)
                    # Микрофон слушал и нашу речь — выбросить эхо из очереди.
                    self.listener.flush()
                    follow_up_until = (
                        time.monotonic() + self.config.follow_up_seconds
                    )
        finally:
            self.listener.stop()
            if self.timers is not None:
                self.timers.stop()


def build_assistant(config: Config, voice: bool) -> Assistant:
    config.ensure_dirs()
    memory = Memory(config.memory_file, config.memory_limit)
    protocols = ProtocolRecorder(config.protocol_dir)
    ai = OllamaAI(config)
    try:
        from knowledge import wikipedia_answer
    except ImportError:  # pragma: no cover
        wikipedia_answer = None
    if ai.enabled:
        ai.warm_up_async()
    timers = TimerManager(storage=config.data_dir / "timers.json")
    facts = FactStore(config.facts_file)
    conversation = Conversation()
    router = CommandRouter(
        config,
        memory,
        protocols,
        knowledge=wikipedia_answer,
        conversation=conversation,
        ai_resolver=ai.resolve_url if ai.enabled else None,
        timers=timers,
        facts=facts,
    )
    tts = TTS(config)
    listener = VoskListener(config) if voice else None
    return Assistant(
        config,
        tts,
        memory,
        protocols,
        router,
        ai,
        listener,
        timers=timers,
        facts=facts,
        conversation=conversation,
    )


def build_ui(assistant: Assistant, force_color: bool = False):
    """Создаёт консольный UI или None, если rich не установлен."""
    try:
        from ui import FridayUI
    except ImportError:
        logger.warning("rich не установлен: UI недоступен (pip install rich)")
        return None
    return FridayUI(assistant, force_color=force_color)


def check_audio(config: Config) -> int:
    """Диагностика: TTS-backend и аудиоустройства (шаг «проверить микрофон»)."""
    tts = TTS(config)
    print(f"TTS backend: {tts.backend()}")
    if sys.platform.startswith("win"):
        print(f"SAPI voice: {config.sapi_voice}")
    else:
        print(f"spd-say: {shutil.which('spd-say') or 'НЕ НАЙДЕН'}")
        print(f"espeak-ng: {shutil.which('espeak-ng') or 'НЕ НАЙДЕН'}")
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        print(f"sounddevice: НЕДОСТУПЕН ({exc})")
        return 1
    print(sd.query_devices())
    print("Устройство по умолчанию:", sd.default.device)
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Friday — голосовой ассистент для Raspberry Pi"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--text",
        action="store_true",
        help="текстовый режим без микрофона (проверка на ПК)",
    )
    mode.add_argument(
        "--ui",
        action="store_true",
        help="консольный интерфейс в стиле neofetch (чат + анимация)",
    )
    parser.add_argument(
        "--color",
        action="store_true",
        help="принудительно включить цвет (если IDE не считает вывод терминалом)",
    )
    parser.add_argument(
        "--no-ui",
        action="store_true",
        help="голосовой режим без консольного UI (для systemd и логов)",
    )
    parser.add_argument(
        "--no-ai", action="store_true", help="принудительно выключить ИИ"
    )
    parser.add_argument(
        "--check-audio",
        action="store_true",
        help="показать аудиоустройства и найти espeak-ng",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="полная диагностика: конфиг, сеть, микрофон, голос",
    )
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="быстрая проверка микрофона и голоса",
    )
    parser.add_argument(
        "--model", type=Path, help="путь к папке Vosk-модели"
    )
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
    if args.no_ai:
        config = dataclasses.replace(config, ai_enabled=False)
    if args.check_audio:
        return check_audio(config)
    if args.doctor or args.selftest:
        from doctor import doctor, selftest

    if args.doctor:
        return doctor(config, voice=not (args.text or args.ui))
    if args.selftest:
        return selftest(config)

    voice = not (args.text or args.ui)
    if not (args.text or args.ui or args.no_ui):
        from health import critical_failures, report as report_checks, validate

        results = validate(config, voice=voice)
        failures = critical_failures(results)
        if failures:
            print("Friday не может запуститься:\n" + report_checks(failures))
            print("\nЗапустите 'python main.py --doctor' для подробностей.")
            return 1

    logger.info("Vosk-модель: %s", config.model_dir)
    logger.info("TTS backend: %s", TTS(config).backend())
    logger.info(
        "ИИ: %s",
        f"включён ({config.ollama_model} @ {config.ollama_url})"
        if config.ai_enabled
        else "выключен",
    )

    assistant = build_assistant(config, voice=voice)
    try:
        if args.ui:
            ui = build_ui(assistant, force_color=args.color)
            if ui is None:
                return 1
            ui.run()
        elif args.text:
            assistant.run_text()
        else:
            ui = (
                None
                if args.no_ui
                else build_ui(assistant, force_color=args.color)
            )
            assistant.run_voice(ui=ui)
    except AudioError as exc:
        logger.error("Аудио: %s", exc)
        return 1
    except KeyboardInterrupt:
        print("\nПока.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
