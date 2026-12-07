"""Память диалога Friday: массив role/content, сохранённый в memory.json."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

ALLOWED_ROLES = {"user", "assistant", "system"}


class Memory:
    """Хранит последние сообщения диалога и переживает перезапуск."""

    def __init__(self, path: Path, limit: int = 40) -> None:
        self.path = Path(path)
        self.limit = max(2, int(limit))
        self.messages: list[dict[str, str]] = []
        self.load()

    def load(self) -> None:
        self.messages = []
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Не удалось прочитать %s: %s", self.path, exc)
            return
        if isinstance(data, dict):
            data = data.get("messages", [])
        if not isinstance(data, list):
            return
        for item in data:
            if not isinstance(item, dict):
                continue
            role, content = item.get("role"), item.get("content")
            if role in ALLOWED_ROLES and isinstance(content, str):
                self.messages.append({"role": role, "content": content})
        self._trim()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps(self.messages, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    def add(self, role: str, content: str) -> None:
        if role not in ALLOWED_ROLES:
            raise ValueError(f"Неизвестная роль: {role}")
        content = content.strip()
        if not content:
            return
        self.messages.append({"role": role, "content": content})
        self._trim()
        self.save()

    def drop_last(self) -> None:
        if self.messages:
            self.messages.pop()
            self.save()

    def clear(self) -> None:
        self.messages = []
        self.save()

    def context(self, limit: int | None = None) -> list[dict[str, str]]:
        messages = (
            self.messages[-limit:]
            if limit is not None and limit > 0
            else self.messages
        )
        while messages and messages[0]["role"] != "user":
            messages = messages[1:]
        return [dict(message) for message in messages]

    def _trim(self) -> None:
        if len(self.messages) > self.limit:
            del self.messages[: len(self.messages) - self.limit]
        # Контекст должен начинаться с реплики пользователя.
        while self.messages and self.messages[0]["role"] != "user":
            self.messages.pop(0)

    def __len__(self) -> int:
        return len(self.messages)


class FactStore:
    """Долговременные факты о пользователе (facts.json)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.facts: list[str] = []
        self.load()

    def load(self) -> None:
        self.facts = []
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Не удалось прочитать %s: %s", self.path, exc)
            return
        if isinstance(data, list):
            self.facts = [
                str(item).strip() for item in data if str(item).strip()
            ]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps(self.facts, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    def add(self, fact: str) -> None:
        fact = fact.strip()
        if fact and fact not in self.facts:
            self.facts.append(fact)
            self.save()

    def all(self) -> list[str]:
        return list(self.facts)

    def clear(self) -> None:
        self.facts = []
        self.save()
