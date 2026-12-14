"""Микрофон, Vosk и распознавание wake word / стоп-слова."""

from __future__ import annotations

import json
import logging
import queue
import re
import threading
import time

from config import Config

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)
_STOP_SYNONYMS = {"стоп", "остановись", "хватит", "прекрати", "стой"}


class AudioError(RuntimeError):
    """Ошибка микрофона, модели или зависимостей."""


def normalize(text: str) -> str:
    """Нижний регистр, ё→е, только слова и цифры."""
    return " ".join(_WORD_RE.findall((text or "").lower().replace("ё", "е")))


def _wake_pattern(stem: str) -> re.Pattern[str]:
    stem = (stem or "пятниц").strip()
    return re.compile(rf"(?<!\w){re.escape(stem)}\w*", re.IGNORECASE)


def has_wake_word(text: str, stem: str = "пятниц") -> bool:
    """«Пятница» в любой форме: пятница, пятницу, пятницы, пятницей…"""
    return bool(_wake_pattern(stem).search(text or ""))


def starts_with_wake_word(text: str, stem: str = "пятниц") -> bool:
    """Только если фраза НАЧИНАЕТСЯ с wake word.

    Иначе посторонняя речь, содержащая слово «пятница», вызывает ответ.
    """
    words = normalize(text).split()
    if not words:
        return False
    return words[0].startswith((stem or "пятниц").replace("ё", "е"))


def strip_wake_word(text: str, stem: str = "пятниц") -> str:
    """Убирает wake word, сохраняя остальную фразу."""
    without = _wake_pattern(stem).sub(" ", text or "")
    return re.sub(r"\s+", " ", without).strip(" \t,.;:!?-")


def is_stop_command(text: str, stop_word: str = "стоп") -> bool:
    """«Стоп» прерывает речь и с именем, и без: «стоп», «пятница, стоп».

    Учитываются синонимы и слова с основой «стоп»/«останов», но только
    в короткой фразе, чтобы не срабатывать на обычный вопрос.
    """
    words = normalize(text).split()
    if not words or len(words) > 4:
        return False
    triggers = {normalize(stop_word)} | _STOP_SYNONYMS
    return any(
        word in triggers or word.startswith("стоп") for word in words
    )


class VoskListener:
    """Фоновый поток: микрофон → Vosk → очередь распознанных фраз."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._stop = threading.Event()
        self._muted = threading.Event()
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._error: Exception | None = None
        self._stop_announced = False

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        try:
            import sounddevice  # noqa: F401
            import vosk  # noqa: F401
        except ImportError as exc:
            raise AudioError(
                "Не установлены vosk/sounddevice. Выполните: pip install -r requirements.txt"
            ) from exc
        if not self.config.model_dir.is_dir():
            raise AudioError(f"Не найдена Vosk-модель: {self.config.model_dir}")
        self._stop.clear()
        self._ready.clear()
        self._stop_announced = False
        self._error = None
        self._queue = queue.Queue()
        self._thread = threading.Thread(
            target=self._worker, name="vosk-listener", daemon=True
        )
        self._thread.start()

    def wait_ready(self, timeout: float | None = 60.0) -> None:
        """Ждёт загрузки модели и открытия микрофона (логи идут раньше UI)."""
        if not self._ready.wait(timeout):
            raise AudioError("Микрофон не запустился за отведённое время")
        if self._error is not None:
            raise AudioError(f"Аудиопоток остановлен: {self._error}")

    @staticmethod
    def _downsample(data: bytes, src: int, dst: int) -> bytes:
        """Линейный resample int16 на чистом Python, без audioop."""
        if src == dst:
            return data
        import array

        samples = array.array("h")
        samples.frombytes(data)
        if not samples:
            return b""
        ratio = src / dst
        out = array.array("h")
        for index in range(int(len(samples) / ratio)):
            pos = index * ratio
            left = int(pos)
            right = min(left + 1, len(samples) - 1)
            fraction = pos - left
            value = samples[left] * (1 - fraction) + samples[right] * fraction
            out.append(int(max(-32768, min(32767, value))))
        return out.tobytes()

    def _worker(self) -> None:
        try:
            import sounddevice as sd
            import vosk

            device_rate = self.config.device_sample_rate
            target_rate = self.config.sample_rate
            ratio = device_rate / target_rate

            logger.info("Загружаю Vosk-модель: %s", self.config.model_dir)
            model = vosk.Model(str(self.config.model_dir))
            recognizer = vosk.KaldiRecognizer(model, target_rate)
            with sd.RawInputStream(
                samplerate=device_rate,
                blocksize=self.config.block_size,
                dtype="int16",
                channels=1,
            ) as stream:
                logger.info(
                    "Микрофон открыт (%s Гц → Vosk %s Гц), слушаю...",
                    device_rate,
                    target_rate,
                )
                self._ready.set()
                while not self._stop.is_set():
                    if self._muted.is_set():
                        time.sleep(0.1)
                        continue
                    data, overflowed = stream.read(self.config.block_size)
                    if overflowed:
                        logger.warning("Переполнение аудиобуфера")
                    raw = bytes(data)
                    if ratio != 1:
                        raw = self._downsample(raw, device_rate, target_rate)
                    if recognizer.AcceptWaveform(raw):
                        text = json.loads(recognizer.Result()).get("text", "").strip()
                        if text:
                            logger.info('\x1b[90mУслышал: "%s"\x1b[0m', text)
                        if text and not (
                            self._stop_announced
                            and is_stop_command(text, self.config.stop_word)
                        ):
                            self._queue.put(text)
                        self._stop_announced = False
                    else:
                        partial = (
                            json.loads(recognizer.PartialResult())
                            .get("partial", "")
                            .strip()
                        )
                        if partial and is_stop_command(
                            partial, self.config.stop_word
                        ):
                            if not self._stop_announced:
                                self._queue.put(partial)
                                self._stop_announced = True
                        elif not partial:
                            self._stop_announced = False
        except Exception as exc:  # noqa: BLE001 — поток не должен падать молча
            self._error = exc
            logger.exception("Ошибка аудиопотока")
            self._ready.set()
            self._queue.put(None)

    def next_text(self, timeout: float | None = None) -> str | None:
        """Следующая распознанная фраза или None по таймауту."""
        try:
            item = self._queue.get(timeout=timeout)
        except queue.Empty:
            return None
        if item is None:
            raise AudioError(f"Аудиопоток остановлен: {self._error}")
        return item

    def flush(self) -> None:
        """Выбросить всё, что микрофон наслышал во время нашей речи."""
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def mute(self, muted: bool = True) -> None:
        """Физически прекратить чтение микрофона (не просто игнорировать)."""
        if muted:
            self._muted.set()
            self.flush()
        else:
            self._muted.clear()

    @property
    def muted(self) -> bool:
        return self._muted.is_set()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
