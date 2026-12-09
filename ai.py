"""Клиент Ollama по HTTP: ИИ живёт на ПК, на Pi модель не ставим."""

from __future__ import annotations

import dataclasses
import json
import logging
import re
import threading
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

from config import Config

SYSTEM_PROMPT = (
    "Ты — Friday, русскоязычный голосовой помощник. Отвечай кратко, 1-2 "
    "предложения, без Markdown и списков, обращайся на «вы». "
    "КРИТИЧЕСКОЕ ПРАВИЛО: если ты не уверен в факте — скажи «Не знаю». "
    "Никогда не выдумывай определения, даты и названия. "
    "Если даны проверенные факты, отвечай ТОЛЬКО на их основе. "
    "Твой ответ будет прочитан вслух."
)

URL_SYSTEM_PROMPT = (
    "Ты определяешь адрес сайта. Верни ТОЛЬКО один URL, начинающийся с https://, "
    "без пояснений, кавычек и Markdown. Если точного сайта не знаешь, верни "
    "ссылку на поиск Google по запросу пользователя."
)

_URL_RE = re.compile(r"https?://[^\s<>\"'`]+")


class AIError(RuntimeError):
    """Ошибка связи с Ollama."""


class AIDisabled(AIError):
    """ИИ выключен в конфигурации."""


class OllamaAI:
    """Тонкий клиент /api/chat. По умолчанию выключен."""

    def __init__(self, config: Config) -> None:
        self.config = config

    @property
    def enabled(self) -> bool:
        return self.config.ai_enabled

    def ask(
        self, messages: list[dict[str, str]], extra_system: str | None = None
    ) -> str:
        """Обычный ответ для голосового диалога."""
        return self._chat(messages, SYSTEM_PROMPT, extra_system)

    def ask_stream(
        self, messages: list[dict[str, str]], extra_system: str | None = None
    ):
        """Потоковый ответ Ollama: отдаёт куски текста по мере генерации."""
        request = self._request(
            messages, SYSTEM_PROMPT, stream=True, extra_system=extra_system
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.config.ai_timeout
            ) as response:
                for raw_line in response:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except ValueError:
                        continue
                    if data.get("error"):
                        raise AIError(str(data["error"]))
                    delta = (data.get("message") or {}).get("content", "")
                    if delta:
                        yield delta
                    if data.get("done"):
                        break
        except (urllib.error.URLError, OSError) as exc:
            raise AIError(
                f"Ollama недоступна по адресу {self.config.ollama_url}"
            ) from exc

    def resolve_url(self, query: str) -> str | None:
        """Превращает название сайта в URL. None, если модель не дала ссылку."""
        answer = self._chat(
            [{"role": "user", "content": f"Открой сайт: {query}"}],
            URL_SYSTEM_PROMPT,
        )
        match = _URL_RE.search(answer)
        if not match:
            return None
        return match.group(0).rstrip(").,;:!?»'\"")

    def _request(
        self,
        messages: list[dict[str, str]],
        system_prompt: str,
        stream: bool,
        extra_system: str | None = None,
        max_tokens: int | None = None,
    ) -> urllib.request.Request:
        if not self.enabled:
            raise AIDisabled("ИИ выключен: установите FRIDAY_AI_ENABLED=1 в .env")
        system = system_prompt
        if extra_system:
            system = f"{system}\n\n{extra_system}"
        payload = {
            "model": self.config.ollama_model,
            "messages": [
                {"role": "system", "content": system},
                *messages,
            ],
            "stream": stream,
            "keep_alive": self.config.ai_keep_alive,
            "options": {
                "num_predict": (
                    max_tokens
                    if max_tokens is not None
                    else self.config.ai_num_predict
                ),
                "temperature": self.config.ai_temperature,
            },
        }
        return urllib.request.Request(
            self.config.ollama_url.rstrip("/") + "/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

    def warm_up(self) -> None:
        """Загружает модель в память, чтобы первый ответ был быстрым."""
        if not self.enabled:
            return
        try:
            request = self._request(
                [{"role": "user", "content": "привет"}],
                SYSTEM_PROMPT,
                stream=False,
                max_tokens=1,
            )
            with urllib.request.urlopen(
                request, timeout=self.config.ai_timeout
            ) as response:
                response.read()
        except (urllib.error.URLError, OSError):
            pass

    def warm_up_async(self) -> None:
        threading.Thread(
            target=self.warm_up, daemon=True, name="ollama-warmup"
        ).start()

    def _chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str,
        extra_system: str | None = None,
    ) -> str:
        try:
            return self._chat_once(messages, system_prompt, extra_system)
        except AIError:
            fallback = self.config.ollama_fallback_model.strip()
            if (
                fallback
                and fallback != self.config.ollama_model
                and self.config.ai_enabled
            ):
                logger.info("Пробую резервную модель %s", fallback)
                original = self.config.ollama_model
                try:
                    self.config = dataclasses.replace(
                        self.config, ollama_model=fallback
                    )
                    return self._chat_once(messages, system_prompt, extra_system)
                finally:
                    self.config = dataclasses.replace(
                        self.config, ollama_model=original
                    )
            raise

    def _chat_once(
        self,
        messages: list[dict[str, str]],
        system_prompt: str,
        extra_system: str | None = None,
    ) -> str:
        request = self._request(
            messages, system_prompt, stream=False, extra_system=extra_system
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.config.ai_timeout
            ) as response:
                raw = response.read()
        except (urllib.error.URLError, OSError) as exc:
            raise AIError(
                f"Ollama недоступна по адресу {self.config.ollama_url}"
            ) from exc
        try:
            data = json.loads(raw.decode("utf-8"))
            answer = data["message"]["content"].strip()
        except (ValueError, KeyError, TypeError) as exc:
            raise AIError("Ollama вернула некорректный ответ") from exc
        if not answer:
            raise AIError("Ollama вернула пустой ответ")
        return answer
